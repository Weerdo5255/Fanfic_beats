# Core spec: helpers, data model, example project, state, undo, project actions, boot

Source: `/home/user/fanfic_fix2/index.html` (one `<script>` block, lines 458-3380). Line numbers below are from that file.
Area covered: lines 460-493 (helpers), 495-786 (example project), 788-800 (state), 803 (`CHUNK`), 1154-1176 (undo),
3047-3081 (project actions), 3355-3378 (boot). Other line ranges are cited only where they write or read the data model.

Fixtures generated from the JS source with node (no hand edits), for parity tests:

- `/tmp/claude-0/s/774633803909/scratchpad/py/spec/fixtures/core_example_makeSample.json`: `JSON.stringify(makeSample(), null, 1)` (in-memory shape, has `sample: true`, stories lack `model`/`textEdited`, the original lacks `al`).
- `/tmp/claude-0/s/774633803909/scratchpad/py/spec/fixtures/core_example_serialized.json`: `JSON.stringify(serialize(makeSample()), null, 1)` (canonical stored shape; this is exactly what `project` holds in a saved project file of the example).
- `/tmp/claude-0/s/774633803909/scratchpad/py/spec/fixtures/core_example_scores.json`: `scoreFic(original, fic)` for fa, fb, fc (with `div` replaced by its event id).

`json.dumps(json.loads(text), indent=1, ensure_ascii=False) == text` holds for all three (checked), so Python can reproduce them byte for byte.

---

## 1. Classification of every name in this area

| Name | Lines | Class | Note |
|---|---|---|---|
| `$`, `$$` | 461-462 | page | DOM query helpers. |
| `esc` | 463 | both | Page: HTML escaping. Python: needed for the HTML report export. Each side has its own copy; the mapping must be identical (see 2.3). |
| `rid` | 464 | python | Server mints every id (project, story, job, beat). |
| `clamp` | 465 | both | Generic. |
| `pct` | 466 | both | Page display; Python exports (Markdown, CSV). JS rounding (see 2.4). |
| `wordCount` | 467 | both | Page: live count in the story dialog; Sources card (Python may also send counts). |
| `nowIso` | 468 | python | All timestamps are written by the server. Exact format required (2.6). |
| `fmtWhen` | 469 | page | Locale date display. |
| `trunc` | 470 | both | Python: `S()` cleaning, quick engine, job titles, error messages. Page: display. |
| `hashStr` | 471 | python | Checkpoint keys in long jobs; change signatures. Page no longer needs it. |
| `slug` | 472 | python | Export file names. |
| `lsGet`, `lsSet` | 473-474 | page | localStorage. Several keys move to Python (5.3). |
| `withTimeout` | 475 | page | Its storage/queue uses go away; it stays only for the page's own fetch timeouts (`/api/config` probe). |
| `sp` | 476 | python | Only used by the example builders. |
| `FNS` | 477 | both | Python is the source of truth (extraction schema enum); page needs it for the beat dialog's function list. |
| `REL` | 478-484 | both | Python is the source of truth for `label` (used in the Markdown export) and `verb`; page keeps `c` (CSS colour token) and labels for chips. |
| `relChip` | 485 | page | HTML chip. |
| `mctx` | 486 | page | Canvas 2D context used only for text measurement. |
| `tw`, `fitText` | 487-493 | both | Page: live map labels. Python: needed only if Python renders the exported map SVG/PNG (it must then measure text in `600 13px Overpass`; see risks). |
| `CH`, `EV`, `DT`, `byPos`, `AL` | 496-506 | python | Example builders. May be replaced by loading the JSON fixture (4.6). |
| `makeSample` | 508-786 | python | Python owns the example project; the page receives it like any project. |
| `P` | 789 | both | Python holds the authoritative project; the page holds a read-only copy of the open project plus its `rev`. |
| `projList` | 790 | both | Python computes it; page renders the project picker. |
| `AI`, `aiState` | 791 | drop | claude.ai sampling engine (`window.claude.use('sample')`). Replaced by the engine status Python reports (`/api/config`); the page keeps a local "checking" state while the first probe runs. |
| `DL` | 792 | drop | claude.ai downloads capability. Python serves exports as HTTP downloads. |
| `ZMIN`, `ZMAX`, `ZSTOPS` | 793 | page | Map zoom range and steps. If Python renders map exports "at the current zoom", the page sends `zoom` with the export request. |
| `ui` | 794 | page | View state. Exception: `ui.undo` moves to Python (section 6). |
| `TAB` | 795 | drop | Per-tab id for BroadcastChannel messages. Replacement: a per-tab client id that the page sends with each edit (needed for per-tab undo, 6.5). |
| `bc`, `bcPost` | 796-797 | drop | BroadcastChannel `cbm-jobs` (messages `{t:'project',pid}`, `{t:'jobs',big}`, `{t:'cmd',op,id,arg}`, each with `from: TAB`). Replacement: server push (SSE or WebSocket) of project and job changes. |
| `orig`, `fics`, `visFics` | 798-800 | both | Python needs them for scoring and exports (the exported map uses `visFics`); page for display. |
| `CHUNK` | 803 | drop | 60000-character text chunks for claude.ai account storage documents. Files on disk have no document size limit. |
| `snapshot` | 1155-1157 | python | Undo snapshot. |
| `pushUndo` | 1158 | python | Undo stack, 20 steps. |
| `materialize` | 1159-1163 | python | Turns the example into a real project on first edit. |
| `mutate` | 1164-1169 | both | Page: sends an edit operation and re-renders. Python (source of truth): push undo, materialize, apply, save, notify. |
| `undo` | 1170-1176 | python | Page only triggers it (button, Ctrl/Cmd+Z). |
| `openProject` | 3048-3059 | both | Page resets view state; Python loads the project (consistently with job writes). |
| `deleteProject` | 3060-3071 | both | Page confirms; Python cancels the project's jobs, deletes the files, tells other pages. |
| `importProject` | 3072-3081 | both | Page uploads the file; Python validates, re-ids, stores. |
| `start` | 3356-3376 | both | Page boot sequence; server start-up (load data, resume the queue). |
| `hot` | 3377-3378 | drop | claude.ai hot-reload hooks (`hot.ready`, `hot.data`, `hot.snapshot` of `{pid, tab}`). Replacement: the page reloads normally; tab comes from `location.hash`, project from "last opened" (5.3). |

Counts: python 15, page 12, both 19, drop 8 (54 names).

---

## 2. Helpers (460-493): exact behaviour

### 2.1 `$(s, r = document)` / `$$(s, r = document)` (461-462) - page
`r.querySelector(s)`; `[...r.querySelectorAll(s)]`.

### 2.2 `rid()` (464) - python
`Math.random().toString(36).slice(2, 9) + Date.now().toString(36).slice(-4)`: up to 7 random base-36 characters
(fewer in the rare case the random string is short) followed by the last 4 base-36 digits of the millisecond clock. Not guaranteed unique.
Uses: project id `'p' + rid()` (1161, 2825, 3078); story id `'s' + rid()` (2823, 2828, 2841); job id `'j' + rid()` (2350);
new beat id `'e' + rid().slice(0, 6)` (2890, so `e` + 6 chars); `TAB` (795).
Python: same alphabet `0-9a-z`; may additionally check for collisions against existing ids. Ids are opaque strings everywhere;
the only hard constraint is that they must not contain `|` (the page encodes beat keys as `c|<eid>` and `f|<fid>|<eid>`, split on `|`, 3206, 2101) -
imported files are not checked for this today.

### 2.3 `esc(s)` (463) - both
`String(s ?? '')` then replace each of `& < > " '` with `&amp; &lt; &gt; &quot; &#39;`. `null`/`undefined` give `''`.
Python must NOT use `html.escape` (it writes `&#x27;` for `'`). Use an explicit table. Note JS `String()` of numbers/booleans
(`String(1.0) === '1'`, `String(true) === 'true'`) differs from Python `str()`; only strings are escaped in practice.

### 2.4 `clamp(v, a, b)` (465), `pct(v)` (466) - both
- `clamp = Math.max(a, Math.min(b, v))`. NaN in gives NaN out (callers guard with `Number(x) || 0` or `isFinite`). Python `max/min` with NaN are order-dependent: guard explicitly.
- `pct(v) = Math.round((v || 0) * 100) + '%'`. `null`/`undefined`/`NaN`/`0` give `'0%'`.
- **JS `Math.round` rounds halves up** (`2.5 -> 3`, `-2.5 -> -2`, `0.49999999999999994 -> 0`). Python `round()` is banker's rounding.
  Use everywhere JS uses `Math.round` (scores, positions, `Math.round(x*10)/10`, `Math.round(x*100)/100`):
  ```python
  def js_round(x):
      f = math.floor(x)
      return f + 1 if x - f >= 0.5 else f
  ```
  (checked against node for 0.5, 1.5, 2.5, -0.5, -1.5, 0.49999999999999994, 12.345*10, 0.125*100.)

### 2.5 `wordCount(t)` (467) - both
Number of `/\S+/g` matches in `String(t || '')`. Python: `len(re.findall(r'\S+', t or ''))` (whitespace sets differ only for exotic code points).

### 2.6 `nowIso()` (468) - python
`new Date().toISOString()`: always `YYYY-MM-DDTHH:MM:SS.sssZ` (UTC, exactly 3 fraction digits, literal `Z`).
**Timestamps are compared as strings** (`textEdited > analyzedAt` 2259; `String(T.updated) > String(P.updated)` 924;
`String(j.finished) > since` 2320; project list sorted by `String(updated)` 1039), and the example and imported files carry
JS-format timestamps, so Python must write exactly this format:
```python
def now_iso():
    t = datetime.now(timezone.utc)
    return t.strftime('%Y-%m-%dT%H:%M:%S.') + f'{t.microsecond // 1000:03d}Z'
```
Never `isoformat()` (gives `+00:00` and microseconds, which sorts wrongly against `...Z` strings).

### 2.7 `fmtWhen(iso)` (469) - page
`''` for falsy input; else `new Date(iso).toLocaleString(undefined, {dateStyle:'medium', timeStyle:'short'})`
(an unparseable string gives `'Invalid Date'`, it does not throw).

### 2.8 `trunc(s, n)` (470) - both
`s = String(s ?? '')`; if `s.length > n` return `s.slice(0, n - 1).trimEnd() + '…'` (U+2026), else `s`.
The result can be shorter than `n` (`trunc('a  b  c', 4) === 'a…'`); `trunc(null, 3) === ''`.
Length and slicing are in **UTF-16 code units** (an astral character counts 2 and can be cut in half); `trimEnd` uses JS
whitespace (includes U+FEFF; excludes U+001C-U+001F which Python `rstrip()` strips). Python port: code points are acceptable;
say so in tests rather than chase surrogate parity.

### 2.9 `hashStr(s)` (471) - python
FNV-1a 32-bit over UTF-16 code units; output `base36(unsigned hash) + ':' + s.length` (length in UTF-16 units). Verified Python twin:
```python
def hash_str(s):
    b = s.encode('utf-16-le', 'surrogatepass')
    h = 2166136261
    for i in range(0, len(b), 2):
        h ^= b[i] | (b[i + 1] << 8)
        h = (h * 16777619) & 0xFFFFFFFF
    return base36(h) + ':' + str(len(b) // 2)   # base36: digits 0-9a-z, base36(0) == '0'
```
Golden values: `'' -> 'ztntfp:0'`, `'a' -> '1r9wi7g:1'`, `'Romeo and Juliet' -> 'piscvr:16'`, `'héllo wörld' -> '1mqk69y:11'`,
`'😀 emoji' -> 'vhhzna:8'`, `'x'*100 -> '1brhbdh:100'`.
Uses: account-storage signatures (834, 838: drop), merge bases `hv` (883: drop), long-extraction checkpoint key
`hashStr(text) + '|' + lim.part + '|' + (deep ? 'd' : '')` (1407), windowed-alignment checkpoint key
`hashStr(full) + '|' + <window ends joined by ','>` (1552). Python only needs self-consistency (no JS checkpoint is ever read by Python).
If Python hashes JSON, note `JSON.stringify` vs `json.dumps` differences (separators, `1.0` vs `1`, non-ASCII escaping).

### 2.10 `slug(s)` (472) - python
`String(s || 'story').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'story'`.
Trim happens before the 40-char cut, so a slug can end in `-`. Non-ASCII letters are dropped (`'Café' -> 'caf'`).
Golden: `'Romeo and Juliet: three fics compared' -> 'romeo-and-juliet-three-fics-compared'`, `'  Café -- Ünïcode!! ' -> 'caf-n-code'`,
`'a'*39 + ' b' -> 'a'*39 + '-'`, `'---' -> 'story'`, `null -> 'story'`, `'İstanbul' -> 'i-stanbul'`. Used only by `baseName()` (3084) for export names.

### 2.11 `lsGet(k)` / `lsSet(k, v)` (473-474) - page
localStorage get/set, swallowing errors (`lsGet` returns `null` on error).

### 2.12 `withTimeout(p, ms)` (475) - page
`Promise.race([Promise.resolve(p).catch(() => null), timer resolving null after ms])`: never rejects; `null` on error or timeout.

### 2.13 `sp(s)` (476) - python
`s ? s.split('|') : []` (`''` gives `[]`, not `['']`).

### 2.14 `FNS` (477) - both (Python is source of truth)
`['setup', 'backstory', 'inciting incident', 'rising action', 'turning point', 'midpoint', 'crisis', 'climax', 'falling action', 'resolution', 'subplot']`
(order matters: it is the enum order in the extraction schema 1255 and the option order in the beat dialog 2854).

### 2.15 `REL` (478-484) - both (Python is source of truth for labels)
```
same:     { label: 'Same beat',  verb: 'Keeps',   c: 'same' }
altered:  { label: 'Altered',    verb: 'Alters',  c: 'alt'  }
inverted: { label: 'Inverted',   verb: 'Inverts', c: 'inv'  }
new:      { label: 'New in fic', verb: 'Adds',    c: 'ink'  }
omitted:  { label: 'Dropped',    verb: 'Drops',   c: 'om'   }
```
`label` is used in the Markdown/HTML export (3159); `c` is a CSS variable name (page only).

### 2.16 `relChip(r)` (485) - page
`<span class="rel ${r}" style="--c:var(--${REL[r].c})"><i></i>${REL[r].label}</span>`.

### 2.17 `mctx`, `tw(s, size = 13, wt = 600)`, `fitText(s, max, size = 13, wt = 600)` (486-493) - page / both
- `tw`: sets `mctx.font = '${wt} ${size}px Overpass, Arial, sans-serif'` and returns `measureText(s).width` (float px).
  Overpass 400/600/800 is loaded from Google Fonts (line 10); before it loads, the browser measures with the fallback.
- `fitText`: `s = String(s || '')`; if `tw(s) <= max` return `s`. Else binary search the largest `lo` in `[0, len]` with
  `tw(s.slice(0, lo) + '…') <= max` (`mid = (lo + hi + 1) >> 1`); return `lo > 1 ? s.slice(0, lo).trimEnd() + '…' : ''`.
- Used only in `mapSVG` (1929, 1943, 1971, 2019, 2020, 2030), which draws both the live map and the exported SVG/PNG/HTML figure.

---

## 3. Data model

### 3.1 Project (`P`, in memory)

| Field | Type | Meaning | Written by |
|---|---|---|---|
| `id` | string | `'example'` for the example; `'p' + rid()` for created, materialized or re-id'd imports; otherwise the imported file's id | makeSample 785; new project 2825; materialize 1161; importProject 3078 |
| `sample` | `true` / `false` / absent | `true` only on the in-memory example. **Never serialized.** | makeSample 785 (`true`); materialize 1161 and importProject 3079 (`false`); undo copies the current value into the restored snapshot 1172 |
| `name` | string | Project name. Page input is a textarea with `maxlength="90"` (line 281); nothing else enforces a length | makeSample; new project (dialog name trimmed, or `` `${title}: fanfic comparison` ``); rename (3286: trimmed, ignored if empty or unchanged); import (+ `' (imported)'` on re-id) |
| `created` | ISO string | Creation time | makeSample (T0); new project; materialize (now); import keeps the file's value (may be missing) |
| `updated` | ISO string | Last save time; the project list sorts on it, newest first | every save of the open project (`queueSave` 1077 sets now); job result saved into a project that is not open (963, 2481); import 3079; merge keeps the later string (924) |
| `originalId` | string | Id of the original story | creation only; there is no UI to change it |
| `ficIds` | string[] | Fanfic story ids in display order (lanes, tiles, export columns) | add fic / copy (push); remove fic (filter); hydrate drops ids with no story (818) |
| `hidden` | string[] | Fanfic ids whose map lanes are hidden (also hidden in the exported map, via `visFics`) | lane chip toggle (3210, `mutate(..., {undo:false})`). Removing a fic does **not** remove its id from `hidden` |
| `stories` | `{[sid]: Story}` | All stories, original and fanfics | see 3.2 |
| `rev` | integer | Storage revision; present on IndexedDB records and copied onto `P` by `hydrate` (816-821). `serialize` omits it | IndexedDB saves (946, 964). Python should keep a per-project `rev` and increment it on every write |

### 3.2 Story (`P.stories[sid]`)

| Field | Type | Meaning | Written by |
|---|---|---|---|
| `id` | string | Same as its key. Example: `o1`, `fa`, `fb`, `fc`; created: `'s' + rid()`. **Unique only within a project** (every materialized example reuses `o1/fa/fb/fc`): key stored stories by `(pid, sid)` | creation; copyFromOther gives a new id |
| `role` | `'original'` / `'fanfic'` | | creation; copyFromOther forces `'fanfic'` |
| `title` | string | Non-empty (dialog requires a trimmed title, toast `Give it a title.`) | creation; edit dialog (2833) |
| `author` | string | `''` if none (hydrate defaults it, 819) | creation; edit dialog |
| `text` | string | The raw text as pasted or loaded, not trimmed. Analysis uses `text.trim()`; "empty" means `!text.trim()` | creation; edit dialog |
| `engine` | `null` / `'claude'` / `'api'` / `'ollama'` / `'quick'` / `'sample'` | Engine of the current `an` | analyse job (2503); copied by copyFromOther. `'claude'` can still appear in imported data and must still display (`engineLabel` 2249-2253: "analysed with Claude") |
| `model` | `null` / string | Model of the current `an` for `api`/`ollama`: `j.modelUsed || j.model || srvDefModel(j.eng) || null`; `null` for other engines | analyse job (2503). Absent on new stories and in the example; serialized as `null` |
| `analyzedAt` | `null` / ISO string | When the text was **read** for the current `an` (captured before the model call, 2491), not when it finished | analyse job (2503) |
| `textEdited` | `null` / ISO string | Last time the text was changed through the edit dialog (only if the text actually changed, 2833). Not cleared by re-analysis; the Sources card warns "The text was edited after the last analysis." while `textEdited > analyzedAt` (2259) | edit dialog |
| `an` | `null` / Analysis | 3.3 | analyse job; beat edits; copyFromOther |
| `al` | `null` / Alignment | Fanfics only (the example original has no `al` key at all; serialized as `null`) | compare job (2549); set to `null` when the fanfic is re-analysed (2505) or copied (2841); beat edits; `stale` flag (3.4) |

New stories are created as `{id, role, title, author, text, engine: null, analyzedAt: null, an: null, al: null}` (2825, 2829) - no `model`/`textEdited` keys.

### 3.3 Analysis `an` (on any story)

Exactly five keys (`cleanAn` 1385, `llmExtract` 1445, `quickExtract` 1708, the example):

| Field | Type | Limits (from `cleanAn` 1364-1386 unless noted) |
|---|---|---|
| `summary` | string | ≤1200 chars (`S(.., 1200)`); quick: `trunc(top 3 sentences, 500)`; long texts: part summaries joined by `' '` unless the consolidation step returns one |
| `logline` | string | ≤280; quick: first sentence `trunc(.., 200)`; long texts: from consolidation, else `''` |
| `themes` | string[] | lowercase, each ≤30, at most 8 (quick: ≤5; long texts: ≤6 before consolidation, ≤8 after) |
| `chars` | Character[] | at most 14 (quick: at most 10, `findNames` 1656) |
| `events` | Event[] | sorted by `pos` ascending; at least one after any analysis (`code: 'empty'` otherwise) |

Character:

| Field | Type | Notes |
|---|---|---|
| `id` | string | `c1..cN`, renumbered in order by `cleanAn` and by the long-text merge (1432); quick: `c1..` by frequency |
| `name` | string | ≤60, non-empty |
| `aliases` | string[] | each ≤50, at most 6 (8 after merging parts) |
| `role` | string | lowercase ≤30, default `'supporting'`. Prompt values: `protagonist, antagonist, deuteragonist, love interest, mentor, ally, foil, supporting, minor`. Quick: `protagonist`, `deuteragonist`, then `supporting`. Scoring weighs `/protag|antag|deuter|love/i` double (1791) |
| `traits` | string[] | lowercase, each ≤40, at most 8 (quick ≤5) |
| `motives` | string[] | each ≤140, at most 4 (read from `motivations` or `motives`; quick ≤3, each ≤80) |
| `arc` | string | ≤220 (quick: `'Not assessed by quick analysis.'`) |

Event:

| Field | Type | Notes |
|---|---|---|
| `id` | string | `e1..eN` in `pos` order after a fresh analysis (1384, 1440, 1702). Manual beats: `'e' + rid().slice(0, 6)`. The example uses `d1..d5` for details and out-of-order ids (`e17` inside `fa`, `fb`; `e15` inside `fc`). **Ids are identifiers, not positions**; only fresh analyses are numbered in order |
| `pos` | number 0-100 | How far through the text the beat is narrated. `cleanAn`: one decimal, clamped to the part's range; quick: one decimal; beat dialog: integer from a 0-100 slider (`Number(...)`) |
| `weight` | `'major'` / `'minor'` / `'detail'` | |
| `fn` | string | Normally one of `FNS`; `cleanAn` lowercases (≤30) and defaults `'rising action'`; quick uses `setup/inciting incident/rising action/midpoint/crisis/climax/resolution` by position; the beat dialog offers `FNS` plus the event's current value |
| `title` | string | ≤70 (`cleanAn` falls back to the summary's first 40 chars); beat dialog: trimmed, required |
| `summary` | string | ≤280 (quick ≤240); beat dialog: trimmed, may be empty |
| `chars` | string[] | Character ids of this analysis, unique, existing |
| `drivers` | `{c, why}[]` | `c` an existing character id, `why` ≤140 non-empty. Manual beats: `[]` |
| `outcome` | string | ≤170; manual beats `''` |

Who writes `an`: the analysis engines (whole object), the beat dialog (event `title/summary/weight/fn/pos`, add, delete), copyFromOther (copy).
Characters, themes, summary and logline have no manual editing UI.

### 3.4 Alignment `al` (fanfic only)

| Field | Type | Meaning |
|---|---|---|
| `beats` | `{[ficEventId]: {o, rel, sim, note}}` | One entry per fic event. `o`: canon event id or `null`; `rel`: `'same'/'altered'/'inverted'/'new'`; `sim`: 0-1 (quick: two decimals); `note`: ≤170 (quick ≤160). `o === null` exactly when `rel === 'new'`. Several fic beats may map to one canon beat (a split beat); scoring keeps the best relation per canon beat (`RELW` same 1 > altered .6 > inverted .3) |
| `omitted` | `{[canonEventId]: note}` | Exactly the canon events no beat maps to; note ≤170, `''` if none |
| `chars` | CharCompare[] | `{o, f, status, traitSim, motiveSim, kept, lost, added, note}`. `o`/`f`: canon/fic character id or `null`. `status`: `'new'` when `o` is null, `'absent'` when `f` is null, otherwise `'faithful'` or `'changed'`. `traitSim`, `motiveSim`: 0-1, both 0 unless `o` and `f` are set. `kept`/`lost`/`added`: trait strings (lowercase ≤40, ≤8). `note` ≤200. Every canon character appears once as `o`; every fic character appears at least once as `f` |
| `charMap` | `{[ficCharId]: canonCharId}` | Fic character to the canon character they are or replace |
| `themes` | `{shared, dropped, added}` | string lists, lowercase ≤30, ≤8 each |
| `divergence` | string | ≤320; `''` for quick |
| `verdict` | string | ≤700; `''` for quick (the page then generates one: `verdictFor` 1804-1809) |
| `engine` | string | `'claude'/'api'/'ollama'` (llmAlign sets `ctx.eng`, 1563), `'quick'`, `'sample'` |
| `stale` | `true` / absent | The comparison was made against beats that changed since. Set on every fic's `al` when the original is re-analysed (2504), or on the new `al` when a compare result lands after either story's `analyzedAt` changed since the job read them (2548, job note `one of the texts was re-analysed meanwhile, so compare it again`). A stale `al` is kept but treated as "not compared": no score (1770), no map links (1895, 1967), no relation in the beat dialog (2857), and the Sources card warns "The original changed since this was compared. Compare again to refresh its matches." |

Who writes `al`: compare jobs (`cleanAl` 1565-1603 / `llmAlign` / `quickAlign` 1710-1761), the beat dialog, re-analysis (stale / null).
Beat dialog rules (non-stale `al` only, except the delete case noted):

- `saveBeat` on a fanfic beat (2893-2897): `beats[eid] = match ? {o: match, rel: <same|altered|inverted from select>, sim: (prev.o === match ? prev.sim : .6), note} : {o: null, rel: 'new', sim: 0, note}`, then `fixOmitted`.
- `saveBeat` on an original beat (2898): `fixOmitted` on every fic with a non-stale `al` (a new canon beat becomes omitted).
- `deleteBeat` on an original beat (2907): in every non-stale fic `al`, beats with `o === eid` become `{o: null, rel: 'new', note: 'Its canon beat was deleted.'}` (sim kept), then `fixOmitted`.
- `deleteBeat` on a fanfic beat (2908): `delete al.beats[eid]` and `fixOmitted` **even when `al` is stale** (a stale `al`'s `omitted` is then rebuilt against the current canon beats). Replicate, or fix deliberately and say so.
- `fixOmitted(p, f)` (2868-2873): drop omitted keys that are now matched or no longer canon events; add `''` for every canon event not matched. Key order: existing keys first, new ones appended in canon event order.

### 3.5 Derived, not stored

- **Scores** (`SC[fid] = scoreFic(orig, fic)` 1768-1801; scoring area owns it): `{retention, order, drift, chars, motives, invention, overall, counts: {same, altered, inverted, omitted, new}, majT, majK, kept, total, status: {canonEid: rel}, best: {canonEid: ficEid}, div: <canon event object or null>, divRel, nf}`; `null` when the original or fic has no `an`, the fic has no `al`, or `al.stale`. Send `div` as an id over the wire.
- **Project list entry** (`projList`, 790, 1034-1039, 1133-1138): `{id, name, updated, nf}` with `nf = ficIds.length`; sorted by `String(updated)` descending (`localeCompare`, which for ISO strings equals plain comparison). The example is not in the list.
- **Other projects' fanfics** (`otherFics` 1054-1068): `{pid, pname, sid, title, author, analysed: !!an}` for every fanfic in every other project; when the open project is not the example, the example's three fanfics are appended with `pid: 'example'`, `pname: 'Example project'`, `analysed: true`.

### 3.6 Stored and file forms

- **Canonical project record** = `serialize(p)` (813-815): `{id, name, created, updated, originalId, ficIds, hidden, stories}` with each story = `storyBody(s, true)` (808-812):
  `{id, role, title, author: author || '', engine: engine || null, model: model || null, analyzedAt: analyzedAt || null, textEdited: textEdited || null, an: an || null, al: al || null, text: text || ''}`
  (key order as written). `sample` and `rev` are not part of it; IndexedDB adds `rev`.
- **hydrate(raw)** (816-821): deep copy; `hidden` defaults `[]`; `ficIds` filtered to ids present in `stories` (default `[]`); every story gets `text` and `author` defaulted to `''`. Nothing else is validated. `serialize(hydrate(serialize(x)))` is idempotent (checked on the example).
- **Project file** (Save file, 3199): `JSON.stringify({format: 'canon-beat-mapper', version: 1, exported: nowIso(), project: serialize(P)}, null, 1)`, named `slug(P.name) + '.json'`. For the example `project.id` is `'example'`. Python: `json.dumps(obj, indent=1, ensure_ascii=False)` matches JS output for this data (keep integral numbers as ints: Python writes `50.0` where JS writes `50`).
- **Browser storage** (drop): IndexedDB `canon-beat-mapper` v2, stores `projects` (keyPath `id`, value = record + `rev`) and `jobs` (keyPath `id`).
- **claude.ai account documents** (drop): `p_<pid>` project meta, `s_<sid>` story meta (`storyBody(s, false)` + `kind, pid, sid, parts`), `x_<sid>_<i>` text chunks of `CHUNK = 60000` chars. Document keys use the bare story id, so two projects with the same story ids (two materialized examples) overwrite each other there; do not carry this over.

### 3.7 Cross-field invariants the port must keep

1. `stories[originalId]` exists with `role: 'original'` (not checked on import; with no original the page shows "This project has no original yet.").
2. `ficIds` has no duplicates and every id is a `role: 'fanfic'` story; every fanfic story is in `ficIds` (merges append missing ones, 904, 922).
3. Within one `an`: event ids unique, character ids unique, `events` sorted by `pos` (stable sort; ties keep insertion order), every `chars[]`/`drivers[].c` names an existing character.
4. Non-stale `al`: `keys(beats)` == the fic's event ids; every non-null `o` is a current canon event id; `keys(omitted)` == canon event ids not referenced by any `o`.
5. `o === null` iff `rel === 'new'`.
6. `al` exists only on fanfics; re-analysing a fanfic sets its `al` to `null`; re-analysing the original marks every fic `al` stale.
7. All timestamps are `toISOString()` strings and are compared as strings.
8. Story ids are unique within a project only.

---

## 4. The example project (495-786)

### 4.1 Builders - python (or replaced by the fixture, 4.6)
- `CH(id, name, role, traits, motives, arc, aliases = '')` (496) -> `{id, name, role, traits: sp(traits), motives: sp(motives), arc, aliases: sp(aliases)}`.
- `EV(id, pos, major, fn, title, summary, chars = '', drivers = '', outcome = '')` (497) -> `{id, pos, weight: major ? 'major' : 'minor', fn, title, summary, chars: sp(chars), drivers, outcome}`;
  `drivers` string `'c1:why one;c2:why two'` is split on `;`, each part split at the **first** `:` (`c`), the rest re-joined with `:` (`why`); `''` gives `[]`.
- `DT(id, pos, fn, title, summary, chars, drivers, outcome)` (498) = `EV(id, pos, 0, ...)` with `weight: 'detail'`.
- `byPos(evs)` (499): sorts in place by `pos` and returns it (used only for the original's events, so `d1..d5` interleave).
- `AL(beats, omitted, chars, themes, divergence, verdict)` (500-506):
  `beats` rows `[ficEid, canonEid|null, rel, sim, note]` -> `beats[ficEid] = {o, rel, sim, note}`;
  `omitted` rows `[canonEid, note]`;
  `chars` rows `[o, f, status, traitSim, motiveSim, kept, lost, added, note]` (`kept/lost/added` are `|` strings);
  `charMap = {f: o}` for rows with both; `themes = {shared, dropped, added}` from three `|` strings; `engine: 'sample'`.

### 4.2 Contents (`makeSample()` 508-786)
- `T0 = '2026-12-01T10:00:00.000Z'` used for `created`, `updated` and every story's `analyzedAt`.
- Project: `{id: 'example', sample: true, name: 'Romeo and Juliet: three fics compared', created: T0, updated: T0, originalId: 'o1', ficIds: ['fa', 'fb', 'fc'], hidden: [], stories: {o1, fa, fb, fc}}`.
- Every story has `engine: 'sample'`, `analyzedAt: T0`, no `model`, no `textEdited`; the original has no `al` key.

| Story | Title / author | Text | Events (major/minor/detail) | Chars | Themes | `al` |
|---|---|---|---|---|---|---|
| `o1` original | Romeo and Juliet / William Shakespeare (summary) | 1960 chars, 339 words (512-518) | 24 (12/7/5): `e1..e19` + `d1..d5`, sorted by `byPos` | 8 | love, feud, fate, haste, death, family | none |
| `fa` fanfic | Wake Before Dawn / lark_and_nightingale | 1232 chars, 218 words (563-567) | 17 (12/4/1), `e17` between `e11` and `e12` | 8 | love, mercy, chance, feud, family | 17 beats (11 same, 3 altered, 2 inverted, 1 new), 8 omitted, 9 char rows (602-632) |
| `fb` fanfic | The Nurse's Tale / angelica_writes | 1345 chars, 274 words (636-644) | 17 (12/4/1), `e17` between `e3` and `e4` | 9 | love, grief, motherhood, guilt, family, fate | 17 beats (10 same, 5 altered, 2 new), 9 omitted, 10 char rows (680-711) |
| `fc` fanfic | Rival Roasters / oatmilk_quill | 1493 chars, 255 words (715-721) | 15 (9/5/1), `e15` between `e7` and `e8` | 9 | love, rivalry, family, business, community | 15 beats (5 same, 7 altered, 2 inverted, 1 new), 10 omitted, 9 char rows (755-783) |

All invariants of 3.7 hold for the example (checked with node): no dangling character references, every fic event has a beat, every canon event is matched or omitted, every canon and fic character appears in `al.chars`.

Golden scores (from the fixture, `overall` to 4 places): fa 0.7601 (retention 0.6716, order 0.9917, div `e17` inverted),
fb 0.7167 (div `e5` altered), fc 0.6619 (div `e6` altered). Full values in `core_example_scores.json`.

### 4.3 Where the example appears
- Boot: shown at once (`start` 3359) while storage loads; replaced by the last project if there is one (3372).
- Project picker (`renderProjSel` 1821-1828): option `value="example"`, label `Example: Romeo and Juliet`, listed first while the example is open, last otherwise; project names truncated to 60 chars; an open project not yet in the list is put first.
- `openProject('example')` (3050): a fresh `makeSample()` every time; does not set `cbm:last` (the following `render()` sets the status line to `sample`, 1819).
- Fallback after deleting the last project (3070) or when the open project is deleted in another tab (1002).
- "Add from another project": the example's three fanfics are offered when the open project is not the example (1066); `fetchStory('example', sid)` (1070) returns `makeSample().stories[sid]`.
- Sources tab button reads `Close example` instead of `Delete project` (2270); `deleteProject` on the example opens the first saved project, or toasts `This is the example. Create a project with New project.` (3061).
- Status line `sample` (1149): `Example project. Your edits become a new project saved to <where>.` (or, with no storage, `Example project. Saving is unavailable here; use Save file to keep work.`). Header note (line 283): "Example project: the original is a summary of Shakespeare's play and the three fanfics and their analyses are samples written for this page. Edit anything to start your own copy."
- `engineLabel` shows `example analysis written for this page` and no date for `engine: 'sample'`.
- The example is never saved: `queueSave` returns while `P.sample` (1076); `syncLive`, `projectGone`, `withProject` and `pendingJob` lookups skip it.

### 4.4 Materialization (`materialize` 1159-1163)
`if (!P.sample) return; P.sample = false; P.id = 'p' + rid(); P.created = nowIso(); lsSet('cbm:last', P.id);`
Triggers:
- every `mutate` (1166) - **including the lane-visibility toggle** (`undo: false`), so hiding a lane of the example creates a project;
- `enqueue` (2358) when a job is queued on the example (the job then belongs to the new id).
What is kept: name, story ids `o1/fa/fb/fc`, all texts and analyses, `engine: 'sample'`, `analyzedAt: T0`, `updated` (overwritten by the save).
The first save writes it as a new project (`queueSave` sets `updated = now`).
Edge cases:
- The undo snapshot of the materializing edit is taken **before** materialization (still `sample: true, id: 'example'`), but `undo` overwrites `s.id`/`s.sample` with the current values (1172): undoing the first edit restores the example's content **as the new project**; it never turns back into the example.
- Two tabs that each edit the example create two separate projects.
- Imported files with `id: 'example'` are re-id'd (3078).

### 4.5 Python design notes for the example
- Python is the single source. `GET project 'example'` returns the canonical record + `sample: true` and is never stored.
- An edit operation addressed to `'example'` makes Python create a new project (`p` + rid, `created = now`) from a fresh example, apply the edit, store it, and return the new id; the page switches to it (and stores it as last opened). Same for queueing a job on the example.
- The beat-dialog staleness guard must survive the id change (the dialog was opened on `'example'`; the edit legitimately lands on the new id).

### 4.6 Porting the example
Recommended: ship `core_example_serialized.json` (add `sample: true` when served) as package data rather than re-typing ~280 lines of prose;
add a parity test that regenerates it from `index.html` with node and compares. If the builders are ported as code instead, the test must compare
`serialize(make_sample())` with the fixture byte for byte (the only non-ASCII character in the example is `é`, 9 times, in "café"; the many apostrophes are written `\'` in the JS source and are plain `'` in the data; double quotes such as `"marry Paris"` are plain ASCII).

---

## 5. State (788-800, 803)

### 5.1 Globals
- `P` (789): the open project (3.1) or `null` before boot.
- `projList` (790): 3.5.
- `AI`, `aiState` (791): claude.ai sampling object; state `'checking' | 'ready' | 'off'` (drop).
- `DL` (792): claude.ai downloads (drop).
- `ZMIN = 0.5`, `ZMAX = 12`, `ZSTOPS = [0.5, 1, 1.5, 2, 3, 4, 6, 8, 12]` (793): map zoom bounds and +/- steps. Semantic zoom: below 1 only major beats, from 1 minor beats too, from 2 small details (`thrOf` 1885).
- `ui` (794), page view state:
  - `tab`: `'scores' | 'matrix' | 'characters' | 'analysis' | 'sources'` (default `'scores'`, synced with `location.hash`);
  - `sel`: selected beat, `{t: 'c', id, auto?: true}` (canon; `auto` when picked by `pickDefault`) or `{t: 'f', fid, id}` (fic beat); reset to `null` on open/import/new project, when an analysis result lands (2506), or when another tab changes that story (928);
  - `fic`: highlighted fanfic id (defaults to the first fic in `render` 1815);
  - `undo`: undo stack (moves to Python, section 6);
  - `dlg`: story dialog `{mode: 'addfic' | 'newproject' | 'edit', sid}`;
  - `edit`: beat dialog `{sid, eid, an, oan, pid}` - `an`/`oan` are the analysis objects the dialog was built from (stale guard);
  - `zoom`: `clamp(Number(lsGet('cbm:zoom')) || 1, ZMIN, ZMAX)`;
  - `mapGeo`: `{L, plotW}` from the last map draw (lane-label width and plot width);
  - `run`: run-options dialog `{kind: 'analyse' | 'compare', sid}`.
- `TAB`, `bc`, `bcPost` (795-797): drop (1, and 9 below).
- `orig()` = `P && P.stories[P.originalId]`; `fics()` = `ficIds` mapped to stories, missing ones skipped; `visFics()` = `fics()` minus ids in `P.hidden` (798-800).
- `CHUNK = 60000` (803): drop.

### 5.2 Replacement for browser-only state
| Today | Provides | Python equivalent |
|---|---|---|
| `P` per tab + `pbase`/`rebaseLive` field merge | Several tabs edit one project without losing each other's fields | Python holds the only copy; each edit is an atomic operation applied to the latest state under a per-project lock; `rev` increments; other pages are pushed the change |
| `bcPost({t:'project', pid})` after every save/delete | Other tabs merge or close the project | Server push event `project` `{pid, rev, deleted?}` (+ ideally the changed story ids, so the page can drop a selection inside a changed story, as 928 does) |
| `TAB` | Ignore own broadcasts | Client id per page; the server can tag events with the originating client |
| `AI/aiState` | Claude engine availability | `/api/config` engine status |
| `hot` | Keep `{pid, tab}` across claude.ai hot reloads | `location.hash` + last-opened project |

### 5.3 localStorage keys
| Key | Today | Recommended owner |
|---|---|---|
| `cbm:zoom` | map zoom | page |
| `cbm:last` | last opened project id (set on open 3056, import 3080, new project 2826, materialize 1162; cleared when deleted elsewhere 1000) | page localStorage (per browser) or Python settings; open question |
| `cbm:local` | projects kept in the browser because the account refused them | drop |
| `cbm:engine`, `cbm:model:<eng>` | default engine and model, remembered when the user runs an analysis | Python settings or page; open question |
| `cbm:qpaused`, `cbm:qconc` | queue paused flag and concurrency 1-3 | Python (the queue lives there) |

---

## 6. Undo (1154-1176)

### 6.1 Exact behaviour
- `snapshot()` (1155-1157): `{...P, ficIds: copy, hidden: copy (default []), stories: deep copy of each story except text, which is shared}` (the copy is made with `text: ''` then the original string put back, to avoid JSON-copying large texts). Includes `id`, `sample`, `updated`, `rev` if present.
- `pushUndo(s = snapshot())` (1158): push; keep at most **20** (drop the oldest).
- `mutate(fn, opts = {})` (1164-1169): `if (opts.undo !== false) pushUndo(); materialize(); fn(P); queueSave(); render();` (the snapshot is taken before materializing and before the change).
- `undo()` (1170-1176): no-op on an empty stack; else pop `s`, set `s.id = P.id`, `s.sample = P.sample`, delete every key of `P` and `Object.assign(P, s)` (same object, so a save already queued still targets this project), `queueSave()`, `render()`, toast `Undone`.
- Keyboard: Ctrl/Cmd+Z (no Shift) when focus is not in an input/textarea/select and no dialog is open (3338). Button `#bUndo` disabled when the stack is empty (1818).
- The stack is cleared on: open project (3058), new project (2826), import (3080), project deleted elsewhere (1002), delete -> example (3070). Not cleared by materialization.

### 6.2 Every undoable edit (call sites)
| Operation | Lines | Effect | Undo step |
|---|---|---|---|
| Rename project | 3286 | `name = trimmed value` (ignored if empty or unchanged) | yes |
| Toggle lane visibility | 3210 | add/remove fic id in `hidden` | **no** (`undo: false`), but still materializes |
| Add fanfic | 2829 | new story + `ficIds.push`; `ui.fic = sid`; optional analyse | yes |
| Edit story | 2833 | `title`, `author`, `text`; `textEdited = now` if the text changed; optional re-analyse | yes |
| Copy fanfic from another project | 2841-2846 | deep copy with new sid, `role: 'fanfic'`, `al: null`; toast `Added “<title>”.`; if the copy has `an` and the original has `an`, queue a compare with `quick` if the copy's engine was quick, else the default engine | yes |
| Remove fanfic | 3234 | confirm `Remove this fanfic?` / `“<title>” and its analysis will be removed from this project. You can undo straight after.` / `Remove`; cancel the fic's live jobs (not on the example); filter `ficIds`, delete the story; toast `Removed. Undo is above the map.` (undo restores the fic but not its cancelled jobs) | yes |
| Save beat | 2883-2901 | 3.3/3.4 | yes |
| Delete beat | 2902-2911 | 3.3/3.4; toast `Beat deleted. Undo is above the map.` | yes |
| Job result landing in the open project | 2453-2475 | `withProject`: in the tab that runs the queue, if that tab has the project open, the pre-result snapshot is pushed (so Undo can take back an analysis or comparison there); if the save then fails, the result is taken back out (fields not changed since) and the undo step removed, and the job fails with `save_failed` (or `gone`) | yes, only in that tab |
| New project, import | 2825, 3077-3080 | replace `P` | clears the stack |

### 6.3 Interaction with other tabs (drop the mechanism, keep the behaviour)
`rebaseUndo` (893-906) rewrites every snapshot in the stack when another tab's save is merged: fields that tab changed (project fields except `ficIds`, whole stories added or removed, per-story fields) are copied into the snapshots; `ficIds` = snapshot order (existing stories) + the other tab's new ids + any fanfic story missing. Result: **undo takes back only this tab's own step and keeps other tabs' changes**.

### 6.4 The beat-dialog guard (`beatDlgStale` 2876-2882)
Before saving or deleting a beat, the dialog checks the project id, that the story still exists, and that `story.an` and `orig().an` are the **same objects** as when it opened (any re-analysis, merge from another tab, or undo replaces them; this tab's own beat edits mutate in place and do not). On mismatch: close, re-render, toast `That text was analysed again or removed while the dialog was open, so the beat was not changed. Open it again.` Python needs a version token (for example a hash of the story's `an` and the original's `an`, sent when the dialog opens and checked when the edit arrives) and an error code the page maps to this toast.

### 6.5 Python design guidance
- Undo history lives in Python, per page/tab (client id) and per project, at most 20 steps.
- Store each step as field-level before/after values for the fields it touched (project fields, `story:<sid>` add/remove, `story:<sid>.<field>`). Undo restores a field's "before" value only if its current value still equals the step's "after" value; fields changed since by another tab or a job stay. This reproduces `rebaseUndo` and the `withProject` take-back rule (2466).
- Undo is itself a write: new `rev`, saved, pushed to other pages; it never un-materializes and keeps the current `id`.
- Decide whether job results are undo steps (today: only in the tab running the queue, if it has the project open). Open question.

---

## 7. Project actions (3047-3081)

### 7.1 `openProject(id)` (3048-3059) - both
1. `await flushSave()` (finish pending saves of the current project).
2. `id === 'example'` -> `P = makeSample()`.
3. Else: status text `Loading project…`; under `lockProject(id)` (the same per-project lock job results use, so a result cannot land between reading and opening) load it and set the merge base. On failure (missing/error): toast `Could not load that project.` (error), re-render the picker, status `saved`, **keep the current project** and return.
4. Success: `cbm:last = id`, status `saved`.
5. Reset `ui.undo`, `ui.sel`, `ui.fic`; render picker and page. (`ui.tab` and zoom are kept.)
Python: `GET project` returns `{project, rev, sample?}` (plus scores if the server computes them for the page), read consistently with job writes (per-project lock or atomic file replace). Page then resets its view state.

### 7.2 `deleteProject()` (3060-3071) - both
1. Example: open `projList[0]` if any, else toast `This is the example. Create a project with New project.`; return.
2. Confirm: title `Delete this project?`, message `“<name>” and every text in it will be removed from <your account|this browser>. Save a project file first if you may want it back.`, button `Delete project`. Cancel -> return.
3. Cancel every live job of the project (`jobCmd('cancelwhere', null, {pid})`).
4. Drop the pending save, wait for running saves, delete the stored project. Error -> toast `Could not delete it.` (error), stop.
5. Tell other tabs (`{t: 'project', pid}`); a tab with it open finds it gone and shows `This project was deleted in another tab.` (error) then opens the example and then its first project (`projectGone` 995-1004). Saves and job results for a deleted project fail with `gone` instead of re-creating it (944, 962, 1096, 2481).
6. Remove from `projList`, toast `Project deleted.`, open the first remaining project or the example (with undo/selection reset).
Python: `DELETE project` cancels the project's jobs, deletes the files, refuses later writes to that id (`gone`), pushes `project deleted` to all pages. The "where" wording needs a Python version (open question).

### 7.3 `importProject(file)` (3072-3081) - both
1. Parse the file as JSON; failure -> toast `That file is not a project file.` (error).
2. Require `data.format === 'canon-beat-mapper'` and `data.project` with truthy `stories` and `originalId`; else toast `That file is not a Canon Beat Mapper project.` (error). `version` and `exported` are not checked.
3. `await flushSave()`; `p = hydrate(data.project)`.
4. If `p.id` is missing, equals `'example'`, or matches an id in the project list: `p.id = 'p' + rid()`, `p.name = p.name + ' (imported)'` (a missing name becomes the string `undefined (imported)`).
   An id that exists in storage but not yet in this tab's list is not detected (it would overwrite).
5. `p.sample = false`, `p.updated = now`; `created` kept as in the file.
6. Open it: undo/selection/fic reset, `cbm:last`, save, render, toast `Opened “<name>”.`
Stories, `an` and `al` are not validated; a malformed file can break rendering. Python: `POST import` (file body); validate as above, re-id against **all stored** ids, and validate story/analysis shapes defensively (reject or repair, and say which). Returns `{pid, name}`.

---

## 8. Boot (3355-3378)

`start(hot)`:
1. `ui.tab` from `location.hash` if it is one of `scores, matrix, characters, analysis, sources`; `hot.tab` overrides it (drop).
2. `P = makeSample()`; render picker and page immediately (the example shows while storage connects).
3. claude.ai only: `window.claude.use('sample')` -> `AI`, `aiState` (`ready`/`off`), re-render, refresh engine pickers, `pump()`; `use('downloads')` -> `DL`. Otherwise `aiState = 'off'` (drop).
4. `probeServer(true)` (deep config probe, 25 s timeout); if the local server answers: re-render, refresh engine pickers, and every 60 s `probeServer(false)` then, if the Sources tab is showing and no dialog is open, re-render it keeping focus.
5. `initStore()`, `listProjects()`; if the status is still `connecting`, set `sample` (or `saved` if the example was already materialized); `want = hot.pid || cbm:last`; **only if the example is still unedited (`P.sample`) and the list is not empty**, open `want` if listed, else the newest project; else just render.
6. `finally`: `initQueue()` (load stored jobs, elect the queue-running tab, resume).
7. claude.ai: register `hot.snapshot(() => ({pid: P && !P.sample ? P.id : null, tab: ui.tab}))`.
8. Entry (3377-3378): `hot.ready(start)` if available, else `start(hot.data || {})`.

Related boot-time listeners (events area): `beforeunload` warns while jobs are live and the queue is not shared (3320, drop: jobs run in Python); `visibilitychange` -> `flushSave()` when hidden (3321, drop: edits are saved when they reach the server).

Python equivalent:
- **Server start-up**: read settings (`.env`), open the data directory, build the project index, load the job store, turn `running` jobs back into `queued` with `attempts - 1` (interrupted starts do not count, 2600-2601), restore queue paused/concurrency, start the worker, serve the page and API.
- **Page boot**: tab from hash; show the example at once (from the server or an embedded copy); fetch config (engine status; refresh every 60 s), project list, queue state; subscribe to the change feed; open last-opened project if listed, else the newest, but not if the user has already edited the example (materialized).

---

## 9. Behaviours of dropped browser machinery that Python must provide (this area)

1. Several tabs on one project never lose each other's edits (field-level merge today). Python: single writer, atomic operations, `rev`, push.
2. A tab with a project open sees other tabs' and jobs' changes without reloading (BroadcastChannel + merge). Python: push events; page refetches or applies.
3. A project deleted in one tab closes in the others with `This project was deleted in another tab.`; nothing re-creates it.
4. Undo in a tab takes back only that tab's step and keeps others' changes (6.3, 6.5).
5. Opening a project is atomic with respect to job results (project lock).
6. Jobs keep running and survive reloads (one tab leads the queue today; jobs in IndexedDB with checkpoints). Python: the server runs the queue; jobs persisted on disk; restart resumes from checkpoints.
7. Queue paused/concurrency are shared by all tabs (localStorage today). Python: server state.

---

## 10. Page needs (data and API calls the display code in this area needs from Python)

1. **Project list**: `[{id, name, updated, nf}]` sorted by `updated` descending (the page adds the example option itself or the server includes a flag).
2. **Get project** `id` (including `'example'`): the full project (all stories with `text`, `an`, `al`), `rev`, `sample` flag; per-fic scores (`overall`, `counts`, `status`, `best`, `div` id, `divRel`, `kept`, `total`, etc.) for tiles, map, matrix and the default selection (`pickDefault` uses `status`).
3. **Edit operations** (each returns `{pid, rev, project or patch}`; `pid` differs from the request when the example was materialized):
   rename project; toggle lane hidden (no undo step); add fanfic (`title`, `author`, `text`, optional analyse with `eng`, `model`, `deep`) -> `sid`;
   edit story (`title`, `author`, `text`, optional re-analyse); remove fanfic (also cancels its jobs); copy fanfic from another project (`fromPid`, `fromSid`) -> `sid` (+ auto compare as in 6.2);
   save beat (`sid`, `eid` or null, `title`, `summary`, `weight`, `fn`, `pos`, `match` or null, `rel`, `note`, staleness token) -> `eid`; delete beat (`sid`, `eid`, token);
   new project (`name`, `title`, `author`, `text`, optional analyse) -> `pid`.
   Errors carry codes the page maps to the existing toasts (`gone`, `stale_dialog`, validation).
4. **Undo** (`pid`, client id) and an "undo available" flag per client (for `#bUndo`).
5. **Delete project** (`pid`).
6. **Import project file** -> `{pid, name}` or an error code for the two messages in 7.3.
7. **Other projects' fanfics** for the copy picker: `[{pid, pname, sid, title, author, analysed}]`, with the example's fanfics when the open project is not the example.
8. **Change feed** (SSE/WebSocket): `project` `{pid, rev, storiesChanged?}`, `project deleted` `{pid}`, `projects list changed`, `jobs changed` `{big}` (and engine status changes if not polled).
9. **Save status** for the status line: each edit acknowledged (`Saved to …`) or failed (`Save failed: <message>`; storage full -> `Storage is full. Delete old projects or save a project file.`).
10. **Constants**: `FNS`, `REL` labels (or the page keeps copies; Python is the source of truth).
11. **Config** at boot and every 60 s: engine availability and defaults.
12. **Last-opened project** if it moves to the server.

---

## 11. Port risks (easy to lose or get wrong)

1. Timestamp format: must be `toISOString()` (`.sssZ`); string comparisons and sorting depend on it.
2. Rounding: JS `Math.round` (half up) vs Python banker's `round` - affects scores, positions, percentages in exports.
3. `trunc`/`S` lengths count UTF-16 code units and use JS `trimEnd` whitespace.
4. `esc` must output `&#39;` (not `&#x27;`); `String()` conversions of numbers/booleans differ from `str()`.
5. `hashStr` is over UTF-16 code units with a `:length` suffix; base 36 lowercase.
6. JSON: `ensure_ascii=False`, `indent=1`, integral numbers as ints; JS objects order integer-like keys first (only matters for odd imported ids such as `"1"`).
7. The example must be byte-identical (about 280 lines of prose and data; see 4.6); it is never stored; materialization changes the id mid-edit, happens on the lane toggle too, keeps story ids `o1/fa/fb/fc`, and undo never reverts it.
8. Story ids are not globally unique (materialized examples share them); key by `(pid, sid)`.
9. `analyzedAt` is the read time, captured before the model call; compare jobs mark their result stale if either story's `analyzedAt` changed during the job.
10. Re-analysing the original marks every fic `al` stale (kept, not deleted); re-analysing a fic sets its `al` to `null`.
11. `fixOmitted` must run after every manual beat change; deleting a canon beat turns matches into `new` with note `Its canon beat was deleted.`; deleting a fic beat rebuilds `omitted` even on a stale `al`.
12. New manual beats: `id 'e' + 6 chars`, `chars: []`, `drivers: []`, `outcome: ''`, `pos` integer, events re-sorted stably by `pos`; a new match gets `sim .6` unless the match is unchanged.
13. `hidden` can hold ids of removed fics; `ficIds` must be filtered to existing stories on load.
14. Undo: 20 steps, per tab, restores content but keeps id; others' changes survive an undo; job-result undo only in the queue-running tab today.
15. Import: re-id on missing id, `'example'`, or collision; `' (imported)'` suffix; keep `created`; set `updated`; ignore `version`.
16. Delete: cancel the project's jobs first; late job results must fail with `gone`, never re-create the project.
17. Boot: do not switch away from the example if the user already edited it during boot.
18. The beat dialog guard must use a content/version token (object identity is not available over HTTP) and must survive example materialization.
19. The exported map uses `visFics` (hidden lanes excluded) and canvas text measurement (`600 13px Overpass`); a Python renderer needs bundled font metrics or the page must render the SVG.
20. Ids containing `|` break the page's beat keys; validate imported ids.

---

## 12. Open questions

1. Where "last opened project", default engine/model and zoom live (page localStorage vs Python settings). Queue paused/concurrency should move to Python.
2. Should job results be undo steps, and for whom (today: only in the queue-running tab with the project open)?
3. Does Python render the exported map (SVG/PNG/HTML figure, needs font metrics for `fitText`) or does the page render the SVG and send it to Python?
4. Wording for "where" in the status line and delete dialog (`your Claude account` / `this browser` today): e.g. `this computer` or the data directory path.
5. Should Python validate and repair imported projects (unknown roles, missing original, malformed `an`/`al`) or keep today's permissive behaviour?
6. Keep accepting `engine: 'claude'` in stored/imported data (display only)? Recommended yes.
7. Should the 90-character name limit be enforced server-side too?
8. Keep the `x-cbm: 1` request-header guard (server.mjs line 1058, returns 403 `forbidden`) on all new mutating endpoints? Recommended yes.
