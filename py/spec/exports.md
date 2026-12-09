# Spec: exports, events and the page markup

Source: `/home/user/fanfic_fix2/index.html`. Line numbers below are index.html lines.
Area covered: exports 3083-3201, events 3203-3353, markup and CSS 1-456. Helpers this area calls but other specs own
are cited by line and spec (core.md, storage.md, map.md, tabs.md, queue.md, quickscore.md, llm.md).

Decision this spec follows: Python builds every export file (PNG, SVG, HTML report, Markdown, CSV, project JSON).
The page asks for a file, receives bytes and downloads them. The page keeps all event handling, the map
interactions, dialogs and the markup. Each handler that changes data becomes a call to Python.

Verified reference material. Everything is under `/tmp/claude-0/s/774633803909/scratchpad/py/spec/exports-harness/`:

| File | What it is |
|---|---|
| `exports_ref.py` | Reference Python port of `slug`/`baseName`, `MIME`, file names, `csvCell`, `buildCsv`, `buildMd`, `buildHtml` (Markdown-to-HTML converter and page template), the project file JSON (`serialize` + `JSON.stringify(.., null, 1)`), the PNG scale rule, and the text encoding of downloads. It imports `quickscore_ref.py` (scores, `verdictFor`, JS rounding) and `map-harness/map_ref.py` (`finding`, `export_svg`, `esc`, `pct`, `js_num`). Port from it. |
| `test_exports_ref.py` | `python3 test_exports_ref.py` (or pytest). Passes now: all 34 scenarios byte-identical to the real JS for csv, md, svg, W, H, html, json, base name and all six file names, plus unit checks. |
| `golden-exports.json` | Per scenario: input project (in-memory shape), `zoom`, `fic`, `refused`, `base`, `files`, and the outputs of the real builders: `csv`, `md`, `svg`, `W`, `H`, `html`, `json`. Date text `12/8/2026`, `exported` `2026-12-08T12:00:00.000Z`, text widths from `fakeMeasure`. |
| `load.mjs`, `scenarios.mjs`, `golden.mjs` | Node sandbox that runs the real index.html code (lines 461-506, 508-786, 793, 798-800, 808-815, 1763-1809, 1811-2125, 2210, 3083-3201) with a fixed `Date`. `node golden.mjs` rewrites the golden file. Scenarios: 19 data edge cases reused from the tabs harness, plus zoom 0.5/3/12, CSV quoting, pipes and asterisks, multi-line text, rounding halves, Unicode names, slug edge cases, empty lists, null fields, lone surrogates, a table line that ends in an emoji, and a fic beat with no alignment entry. |

---

## 1. Classification

### 1.1 Exports (3083-3201)

| Name | Lines | Class | Note |
|---|---|---|---|
| `baseName()` | 3084 | python | `slug(P.name)`; file name stem (2.3). |
| `MIME` | 3085 | python | Content types (2.3). Python sends them as `Content-Type`. The page no longer needs the table because it downloads the Blob it receives. |
| `plainDownload(filename, data)` | 3087-3092 | page | Downloads a Blob through a hidden `<a download>`, then revokes the object URL after 60 s. Keep it for the bytes fetched from Python. |
| `saveFile(filename, data, kind)` | 3093-3100 | page | Keep the `plainDownload` path and the `showOut` fallback. Drop the `DL` branch (claude.ai downloads capability: `DL.save`, error codes `declined` -> toast `Download cancelled.`, `rate_limited` -> `Another download is waiting. Try again in a moment.`). Drop the `window.claude` test. |
| `showOut(filename, data, kind)` | 3101-3110 | page | Fallback dialog `#dlgOut`. It shows the content to copy (text kinds) or the image to save (PNG) when a download cannot start. Today it is used on claude.ai and in the rare case where `plainDownload` throws. Keep it as the fallback (cheap), or drop it (open question 3). |
| `exportSvg()` | 3111 | python | `mapSVG(true, 1280)`. map.md section 5 specifies it. Here it is used by SVG, PNG and HTML. |
| `svgToPng(svg, w, h)` | 3112-3124 | python | Rasterise the export SVG (2.9). The page copy can stay as a fallback only (open question 1). |
| `csvCell(v)` | 3125 | python | 2.5. |
| `buildCsv()` | 3126-3139 | python | 2.5. |
| `buildMd()` | 3140-3168 | python | 2.6. |
| `buildHtml()` | 3169-3188 | python | 2.7. |
| `doExport(kind)` | 3189-3201 | both | Page: closes `#dlgExport`, requests the file, downloads it, and maps errors to the same toasts. Python: precondition check, build, file name, error codes (2.2, 2.10). Python is the source of truth for the refusal rule. |

Helpers this area uses (owned elsewhere): `slug` 472, `esc` 463, `pct` 466, `nowIso` 468 (core.md 2.3-2.10),
`REL` 478-484 (core.md 2.15), `orig`/`fics`/`visFics` 798-800, `serialize`/`storyBody` 808-815 (storage.md 2.2),
`SC`/`scoreFic`/`computeAll`/`canonNum`/`verdictFor` 1767-1809 (quickscore.md), `finding` 1829-1840 and `mapSVG` 1898-2043
(map.md), `CST` 2210 (tabs.md 3.8), `toast` 2721, `DL` 792 (drop, core.md).

### 1.2 Events (3203-3353)

All listeners stay in the page except `beforeunload` (drop). The "Python call" column lists the request the handler
must make in the Python version. A blank cell means the handler is display-only.

| Listener | Lines | Class | Calls today | Python call |
|---|---|---|---|---|
| document `click` dispatcher | 3204-3238 | page | see 3.1-3.3 | per branch |
| `#mapWrap` `keydown` Enter/Space on `[data-k]` | 3239 | page | fires a synthetic click, then re-focuses the same `data-k` node after the redraw (`setTimeout 0`, `CSS.escape`) | |
| `mapWrap` constant | 3241 | page | | |
| `zAcc`, `zAx`, `zRaf`, `zoomBy(f, x)` | 3242-3243 | page | rAF-batched zoom (3.6) | |
| `#mapWrap` `wheel` (passive: false) | 3244-3249 | page | Ctrl/Cmd+wheel zoom | |
| `#mapWrap` `scroll` (passive) | 3250 | page | `updHeads` 2064 | |
| `touchPts`, `pinch`, `drag`, `justDragged` | 3251 | page | pointer state | |
| `#mapWrap` `pointerdown` | 3252-3260 | page | starts pinch / drag | |
| `endPtr`, `pointerup`, `pointercancel` | 3261-3265 | page | ends pinch / drag | |
| `#mapWrap` `click` (capture phase) | 3266 | page | swallows the click right after a drag | |
| `#mapWrap` `pointermove` | 3267-3283 | page | pinch zoom, drag pan, tooltip | |
| `#mapWrap` `pointerleave` | 3284 | page | hides `#tip` | |
| `#projSel` `change` | 3285 | page | `openProject(value)` 3048 (`'example'` opens the example) | get project |
| `#pname` `change` | 3286 | page | trimmed; empty or unchanged restores `P.name`; else `mutate(p => p.name = v)` (undoable) | rename project |
| `#pname` `keydown` Enter | 3287 | page | `preventDefault`, `blur()` (commits through `change`) | |
| `#pname` `input` | 3288 | page | `fitName` 1843 (auto height) | |
| `#bNew` `click` | 3289 | page | `openStoryDlg('newproject')` 2783 | |
| `#bAddFic` `click` | 3290 | page | `openStoryDlg('addfic')` (no `orig()` check, unlike `data-act="addfic"`) | |
| `#bUndo` `click` | 3291 | page | `undo` 1170 | undo |
| `#bOpen` `click` | 3292 | page | `#openFile.click()` | |
| `#openFile` `change` | 3293 | page | clears `value` (so the same file can be chosen again), then `importProject(file)` 3072 | import project file |
| `#bSave` `click` | 3294 | page | `doExport('json')` | export json |
| `#bExport` `click` | 3295 | page | `#dlgExport.showModal()` | |
| `#jobStop` `click` | 3296 | page | `jobCmd('cancel', dataset.jid)` if `data-jid` is set (the pill's running job, set at 2690) | job cancel |
| `#jobOpen` `click` | 3297 | page | `openJobs(true)` 2713 | |
| `#bJobs` `click` | 3298 | page | `openJobs(panel.hidden)` (toggle) | |
| `#jpClose` `click` | 3299 | page | `openJobs(false)` | |
| `#jpPause` `click` | 3300 | page | `jobCmd('pause', null, !Q.paused)` | queue pause/resume |
| `#jpConc` `change` | 3301 | page | `jobCmd('conc', null, value)` (1-3) | queue concurrency |
| `#jpClear` `click` | 3302 | page | `jobCmd('clear')` | clear finished jobs |
| `#jobsPanel` `keydown` Escape | 3303 | page | `preventDefault`, `openJobs(false)` | |
| `#zIn` / `#zOut` `click` | 3304-3305 | page | `zoomStep(1)` / `zoomStep(-1)` 2083 | |
| `#zFit` `click` | 3306 | page | `zoomTo(1)`; `mapWrap.scrollLeft = 0` | |
| `#zRange` `input` | 3307 | page | `zoomTo(2 ** value)` (range -1 .. 3.585 = log2 0.5 .. log2 12) | |
| `#dsEngSel` `change` | 3308 | page | removes `data-auto` (stops following the default engine), `fillModelSel(#dsModel, eng, defModel(eng))`, `updEngineUi()` | model list for engine |
| `#drEng` `change` | 3309 | page | `fillModelSel(#drModel, ..)`, `updRunUi()` | model list for engine |
| `#drGo` `click` | 3310 | page | `runFromDlg` 2927 | enqueue |
| `#fRun` `submit` | 3311 | page | unless the submitter is a `value="cancel"` button: `preventDefault`, `runFromDlg()` | enqueue |
| `#engSave` `click` | 3312 | page | `saveEngines(false)` 3018 | save engine settings |
| `#dlgEng` `close` | 3313-3316 | page | refreshes the engine and model pickers of `#dlgStory` / `#dlgRun` if they are still open underneath | |
| Enter in an `<input>` of `#fEng`, `#fRun`, `#fStory` | 3317-3318 | page | `preventDefault` (otherwise the header Close button is the implicit submit), then `saveEngines(false)` / `runFromDlg()` / nothing. Ignored while `e.isComposing` (IME). | as the action |
| `#fEng` `submit` | 3319 | page | unless cancel: `preventDefault` | |
| `window` `beforeunload` | 3320 | drop | warns before closing when the queue lives only in this tab (`!Q.db`) and a job is live | none: jobs run in Python (queue.md) |
| `document` `visibilitychange` | 3321 | page | `flushSave()` when hidden | flush the page's pending edits, if the page batches them (storage.md 9) |
| `#dsLoad` `click` | 3322 | page | `#dsFile.click()` | |
| `#dsFile` `change` | 3323 | page | clears `value`, `loadIntoText(file)` 2809 | |
| `#dsText` `input` | 3324 | page | `updWc` 2798 | |
| `#dsText` `dragover` / `drop` | 3325-3326 | page | allow drop; first dropped file -> `loadIntoText` | |
| `#dsSave` / `#dsGo` `click` | 3327-3328 | page | `submitStory(false)` / `submitStory(true)` 2814 | new project / add fanfic / edit story (+ enqueue) |
| `#fStory` `submit` | 3329 | page | unless cancel: `preventDefault` (no action) | |
| `#fBeat` `submit` | 3330 | page | unless cancel: `preventDefault`, `saveBeat()` 2883 | save beat |
| `#dbOk` / `#dbDel` `click` | 3331-3332 | page | `saveBeat` / `deleteBeat` 2902 | save / delete beat |
| `#dbPos` `input` | 3333 | page | `#dbPosOut` text = `value + '%'` | |
| `#dbMatch` `change` | 3334 | page | `#dbRel.disabled = !value` | |
| `#doCopy` `click` | 3335 | page | `navigator.clipboard.writeText(textarea)` -> toast `Copied.`; on failure selects the text, toast `Select all and copy.` (error) | |
| `document` `keydown` shortcuts | 3336-3346 | page | 3.7 | undo (Ctrl/Cmd+Z) |
| `window` `hashchange` | 3347 | page | `#scores|#matrix|#characters|#analysis|#sources` different from `ui.tab` -> `ui.tab = h; renderTab()` | |
| `lastW`, `ro` (ResizeObserver on `#mapWrap`) | 3348-3350 | page | `drawMap()` when `P` is set and the width changed by more than 4 px | |
| `nameW`, ResizeObserver on `#pname` | 3351-3352 | page | `fitName()` when the width changed (and is non-zero) | |
| `document.fonts.ready` | 3353 | page | `fitName()`; `drawMap()` if `P` (labels were fitted with fallback widths before Overpass loaded) | |

### 1.3 Markup and CSS (1-456)

| Part | Lines | Class | Note |
|---|---|---|---|
| `<head>`: charset, viewport, `<title>Canon Beat Mapper</title>` | 1-6 | page | |
| `<meta name="claude:search" ...>` | 7 | drop | Description for claude.ai listings. It does nothing outside claude.ai, so it is harmless to keep. |
| Google Fonts preconnect and Overpass stylesheet (400/600/800) | 8-10 | page | The live map measures text with Overpass (`document.fonts.ready` redraw). The Python server must allow these hosts in its CSP (4.7), or bundle the font (open question 6). |
| CSS | 11-261 | page | 4.6. |
| Hero / header | 264-288 | page | 4.2. |
| Map section | 290-311 | page | 4.2. |
| Tabs section | 313-324 | page | 4.2. |
| Job pill `#job` | 326 | page | 4.2. |
| Jobs panel `#jobsPanel` | 327-337 | page | 4.2. The `#jpNote` text changes in Python (4.8). |
| `#toast`, `#tip` | 338-339 | page | |
| `#dlgStory` | 341-373 | page | 4.3. |
| `#dlgBeat` | 375-398 | page | 4.3. |
| `#dlgConfirm` | 400-406 | page | 4.3. |
| `#dlgExport` | 408-423 | page | 4.3. |
| `#dlgRun` | 425-440 | page | 4.3. |
| `#dlgEng` | 442-448 | page | 4.3. The body is generated by `renderEngBody` (llm.md). |
| `#dlgOut` | 450-456 | page | Fallback dialog for `showOut` (open question 3). |

---

## 2. Exports

### 2.1 What an export reads

| Input | Today | Python |
|---|---|---|
| Project | `P` in memory, including edits not yet saved | the stored project. The page must make sure its own edits were acknowledged first. Today the export sees the tab's in-memory state, so the page should `await` its pending edit requests before it asks for a file. |
| Scores | `SC`, recomputed by every `render()` (`computeAll` 1802) | `compute_all(project)` at export time (same function as quickscore.md) |
| `ui.zoom` | page, `localStorage['cbm:zoom']` | request parameter `zoom`. It affects only the SVG/PNG/HTML figure (map.md 5.2). Clamp to [0.5, 12]. Default 1. |
| `ui.fic` | page | request parameter `fic`. Only the figure uses it: that lane's title is bold (map.md 5.2). Default: the first existing id in `ficIds`. |
| `P.hidden` | project | project. Only the figure uses it. CSV and Markdown cover every fanfic, hidden or not. |
| Date in the Markdown/HTML header | `new Date().toLocaleDateString()`: the browser's locale and time zone, e.g. `12/8/2026` in en-US | request parameter `date` (the page sends its own `toLocaleDateString()`), so the files match today. Default when absent (CLI): local date as en-US `M/D/YYYY` with no zero padding. |
| `exported` in the project file | `nowIso()` | Python `now_iso()` (core.md 2.6: `YYYY-MM-DDTHH:MM:SS.sssZ`) |

The export dialog's note (line 412) tells the user that graphs show the lanes switched on, at the current zoom, while
reports cover every fanfic and every beat. Keep that behaviour.

### 2.2 `doExport(kind)` (3189-3201): preconditions, file names, errors

1. Close `#dlgExport` (a no-op when called from `#bSave`).
2. If `kind !== 'json'` and the original is missing or has no `an`: toast `Analyse the original first.` (error), stop.
   Python: refuse with code `not_analysed` (HTTP 409) and that message. JSON export is always allowed, including for the
   example project (`id: 'example'`) and for projects with nothing analysed.
3. Build and save:

| kind | File name | Content | Built by |
|---|---|---|---|
| `png` | `<base>-beat-map.png` | PNG of the export SVG (2.9) | `exportSvg` + `svgToPng` |
| `svg` | `<base>-beat-map.svg` | `exportSvg().svg` | map.md 5 |
| `html` | `<base>-report.html` | `buildHtml()` | 2.7 |
| `md` | `<base>-report.md` | `buildMd()` | 2.6 |
| `csv` | `<base>-beat-matrix.csv` | `buildCsv()` | 2.5 |
| `json` | `<base>.json` | project file | 2.4 |

4. On success, `saveFile` toasts `Saved <filename>` (not an error).
5. Any exception: if `e.code === 'too_big'`, toast `e.message + ' Zoom out, or export SVG.'`, which is
   `The map is too large to export as PNG at this zoom. Zoom out, or export SVG.` (error). Otherwise `Export failed.` (error).
   An unknown `kind` does nothing and shows no toast. Python: answer 404 or 400 `bad_kind`.

### 2.3 Names, types, bytes

- `<base>` = `slug(P.name)` (core.md 2.10): `String(s || 'story').toLowerCase()`, runs of `[^a-z0-9]` become `-`, one
  leading and one trailing `-` removed, cut to 40 characters (after the trim, so the result can end in `-`), and `'story'`
  if empty. Goldens: `romeo-and-juliet-three-fics-compared`; `'a'*39 + ' b and more'` -> `'a'*39 + '-'`;
  `'!!! ???'` -> `story`; `'Café 🎭 — 東京: «AU» crossover with a very long name indeed!!'` -> `caf-au-crossover-with-a-very-long-name-i`.
  File names are therefore always ASCII.
- `MIME`: `png image/png`, `svg image/svg+xml`, `html text/html`, `md text/markdown`, `csv text/csv`, `json application/json`.
  `plainDownload` adds `;charset=utf-8` to every text Blob. The PNG Blob from `canvas.toBlob` is `image/png`.
  Python `Content-Type`: `<mime>;charset=utf-8` for the five text kinds, `image/png` for PNG.
- Bytes: UTF-8, **no BOM**. A browser Blob replaces lone surrogates with U+FFFD (`EF BF BD`). Python must do the same
  (`exports_ref.encode_text`). Lone surrogates do reach export text: `trunc`/`S()` cut strings in UTF-16 units and can
  leave half an emoji in stored titles, and the HTML table converter can split an emoji (2.7). In the JSON project file
  they are written as `\udxxx` escapes instead (2.4).
- Line endings `\n` everywhere. No final newline in CSV, Markdown or JSON. The HTML ends with `</html>`, the SVG with `</svg>`.

### 2.4 Project file (JSON) (3199)

storage.md 3.1 gives the format. The exact producer is
`JSON.stringify({ format: 'canon-beat-mapper', version: 1, exported: nowIso(), project: serialize(P) }, null, 1)`.
`json.dumps(obj, indent=1, ensure_ascii=False)` reproduces it, verified for all 34 scenarios (`exports_ref.project_file`),
with these extra rules:
- **Numbers.** JS has one number type, so `12.0` prints as `12`. Python must print integral floats as integers, which
  matters for positions and scores that Python computes as floats. NaN and Infinity become `null` (JSON.stringify).
  `exports_ref._jsonable` does both.
- **Lone surrogates** are written as lowercase `\udxxx` escapes (well-formed `JSON.stringify`). Python's
  `ensure_ascii=False` writes them raw, and then UTF-8 encoding fails. Escape them (`exports_ref.project_file`).
- **Key order** follows `serialize`/`storyBody`. Project: `id, name, created, updated, originalId, ficIds, hidden, stories`.
  Story: `id, role, title, author, engine, model, analyzedAt, textEdited, an, al, text`, with defaults `author ''`,
  `engine/model/analyzedAt/textEdited/an/al null` when falsy, and `text ''`. Inside `an`/`al`, the stored order is kept.
  `stories` iterates `Object.values(p.stories)`. In JS own-key order, array-index-like ids (`'0'`, `'12'`) come first in
  numeric order, then the rest in insertion order. Normal ids (`o1`, `s…`) are never numeric, but imported files may have
  numeric ids. `exports_ref.js_key_order` emulates the order.
- `sample` and `rev` are never written.

### 2.5 CSV (`csvCell` 3125, `buildCsv` 3126-3139)

`csvCell(v)`: `s = String(v ?? '')`. If `s` contains `"`, `,` or `\n`, it becomes `'"' + s.replace(/"/g, '""') + '"'`.
Otherwise it stays as it is. **A lone `\r` does not trigger quoting**, and neither do leading or trailing spaces.
Python's `csv` module quotes differently (it also quotes on `\r`), so write the cells by hand. Numbers print as JS numbers.

Rows (cells joined by `,`, rows joined by `\n`):

1. If the original is missing or has no `an`, the whole file is `No analysis yet` (unreachable through `doExport`).
2. Header: `#`, `Canon beat`, `Weight`, `Function`, `Canon position %`, then for **every** fanfic in `ficIds` order that
   exists (hidden lanes and uncompared fics included) four cells: `<title>: relation`, `<title>: position %`,
   `<title>: beat`, `<title>: note`. `<title>` is the raw title (template literal, `null` -> `null`).
3. One row per canon event, in `o.an.events` order (sorted by `pos`):
   `i + 1`, `e.title`, `e.weight`, `e.fn`, `Math.round(e.pos)`, then per fanfic, using `s = SC[f.id]`:
   - `s` null (no `an`, no `al`, or `al.stale`): `not compared`, ``, ``, ``
   - `s.status[e.id]` missing (= omitted): `dropped`, ``, ``, `f.al.omitted[e.id] || ''`
   - otherwise, with `fe` = the fic event whose id is `s.best[e.id]` and `b = f.al.beats[fe.id]`: the raw status key
     (`same`, `altered` or `inverted`, **not** the label), `Math.round(fe.pos)`, `fe.title`, `b.note || ''`.
     When several fic beats match one canon beat, only `best` is shown: the highest `RELW`, and on a tie the first in
     fic order (quickscore.md).
4. New-beat rows. For each fanfic `f` in fic order whose `SC[f.id]` is not null, and for each event `e` of `f.an.events`
   in order where `b = f.al.beats[e.id]` is missing, or `!b.o`, or `b.rel === 'new'`: five empty cells, then for every
   fanfic `g` four cells: `new`, `Math.round(e.pos)`, `e.title`, `b ? b.note : ''` when `g === f`, else four empty cells.
   Beats whose `b.o` names a canon id that no longer exists are **neither** canon-row matches nor new rows. They vanish
   from the CSV and the Markdown, although `scoreFic` counts them as new (scenario `tabs:dangling-canon-ref`).
5. An empty row, which is an empty line.
6. Similarity: ``, `Similarity`, ``, ``, ``, then per fanfic `pct(SC[f.id].overall)` (or `` if not compared) and three empty cells.

Example (sample project, first lines):
```
#,Canon beat,Weight,Function,Canon position %,Wake Before Dawn: relation,Wake Before Dawn: position %,Wake Before Dawn: beat,Wake Before Dawn: note,...
1,Street brawl,minor,setup,3,same,3,Brawl in the square,"The same brawl, told in a line.",dropped,,,No opening brawl; ...
```
and the last two lines: an empty line, then `,Similarity,,,,76%,,,,72%,,,,66%,,,`.

### 2.6 Markdown (`buildMd` 3140-3168)

The builder pushes items onto `L` and returns `L.join('\n')`. **`Array.join` turns `null`/`undefined` items into `''`**,
while template literals print `null`/`undefined`. So a null `o.an.summary` becomes an empty line, but a null
`e.summary` inside a template prints `null`. Items may contain `\n` (summaries, notes). The HTML converter splits the
joined text, not the items. Line by line (a blank entry below means an empty line):

```
# <P.name>

Beat comparison exported <date> from Canon Beat Mapper.

**Finding:** <finding()>

```
Here the builder stops if the original is missing or has no `an`. Otherwise:
```
## Scores

| Fanfic | Similarity | Same | Altered | Inverted | Dropped | New | Order | Motives | Characters | First departure |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
```
Then one row per fanfic (fic order, hidden ones included):
- scored: `| <title> | <pct(overall)> | <same> | <altered> | <inverted> | <omitted> | <new> | <pct(order)> | <pct(motives)> | <pct(chars)> | <canonNum(div.id)>. <div.title> |`,
  where the last cell is `none` when `s.div` is null.
- not scored: `| <title> | not compared | | | | | | | | | |`.
Titles are **not** escaped for `|` here, so a `|` in a title adds a cell. Keep this as it is.
```

## Original: <o.title>[ (<o.author>)]          (author part only if truthy)

[*<o.an.logline>*                              (only if truthy, then an empty line)
]
<o.an.summary>                                 (raw item: null/undefined -> empty line)

Themes: <o.an.themes.join(', ')>

### Beats

1. **<title>** (<weight>, <fn>, <Math.round(pos)>%): <summary>      (one per canon event, numbered i + 1)

### Characters

- **<name>** (<role>): <traits.join(', ')>. Wants <motives.join('; ') || 'n/a'>.      (one per canon character)
```
Then for each fanfic, in fic order:
```

## Fanfic: <f.title>[ by <f.author>]

```
- not scored: the single line `Not compared with the original yet.`, then the next fanfic.
- scored:
```
**<pct(overall)> similar.** <verdictFor(f, s)>

[**Where it departs:** <f.al.divergence>     (only if truthy, then an empty line)
]
| # | Canon beat | In this fic | Relation | Note |
|---:|---|---|---|---|
| <i+1> | <e.title> | <fe.title> (<Math.round(fe.pos)>%) or — | <REL[st].label> | <note with every | replaced by /> |
```
  `st = s.status[e.id] || 'omitted'`, and `fe` is the `best` fic event unless the beat is omitted. `note` is
  `f.al.beats[fe.id].note` when matched, else `f.al.omitted[e.id]`, then `|| ''`. `—` is U+2014. Labels: `Same beat`,
  `Altered`, `Inverted`, `Dropped`. Canon and fic titles in this table are not `|`-escaped.
  If the fic has new beats (same test as CSV row 4):
```

**Beats the fic adds:**

- <e.title> (<Math.round(e.pos)>%): <e.summary>
```
  Then always:
```

**Characters:**

- <oc ? oc.name : '(new)'>[ → <fc.name>]: <CST label>[ (motives <pct(motiveSim)>, traits <pct(traitSim)>)][. <note>]

Themes kept: <shared.join(', ') || 'none'>. Dropped: <dropped... || 'none'>. Added: <added... || 'none'>.
```
  One character line per `f.al.chars` entry, in order. `oc` is the canon character with id `a.o` (only if `a.o` is
  truthy). `fc` is the fic character with id `a.f`. ` → <fc.name>` (U+2192) appears when `fc` exists and either there is
  no `oc` or the names differ. The CST labels are `Faithful`, `Changed`, `Absent` and `New`. An unknown `status` throws,
  which shows as `Export failed.`. The sims part appears only when both `a.o` and `a.f` are truthy, and the note part only
  when `a.note` is truthy.

Finally:
```

## Method

Similarity = 40% beats kept (same 1, altered 0.6, inverted 0.3; major beats count double, small details half) + 10% order preserved + 20% motivation match + 15% character match + 15% (1 − share of invented beats).
```
(`−` is U+2212.) Numbers: `pct` and `Math.round` use JS half-up rounding (core.md 2.4). Positions such as `2.5`
print `3`, and Python's `round` would print `2` (scenario `rounding-halves`).

### 2.7 HTML report (`buildHtml` 3169-3188)

`md = buildMd()`, `{svg, W} = exportSvg()`. The converter walks `md.split('\n')` and keeps two states, `inTable` and
`inList` (`''`, `'ol'` or `'ul'`). `close()` emits `</table>` if a table is open, then `</ol>`/`</ul>` if a list is open.
`inline(s)` = `esc(s)`, then `/\*\*(.+?)\*\*/g` -> `<strong>$1</strong>`, then `/\*(.+?)\*/g` -> `<em>$1</em>`.
JS `.` does not match `\n \r    `. Python's `.` matches all of these except `\n`, so use `[^\n\r  ]`.
`esc` writes `&#39;` for `'`, not `html.escape` (core.md 2.3). For each line `ln`, in this order:
1. Starts with `|`: skip it if it fully matches `^\|[-:|]+\|$` (separator). Otherwise
   `cells = ln.slice(1, -1).split('|').map(trim)`. `slice` counts UTF-16 units: a line ending in an emoji loses half of
   it, which leaves a lone surrogate (scenario `table-line-ends-in-emoji`). `trim` is JS `trim` (Unicode whitespace plus
   `﻿`; use `js_trim`). If no table is open: `close()`, `<table>`, then `<tr>` + `<th>inline(c)</th>`… + `</tr>`
   (the first row of every table is a header row). Otherwise `<tr>` + `<td>…</td>`… + `</tr>`.
2. Fully matches `^(\d+)\. (.*)$`: open `<ol>` if `inList !== 'ol'` (after `close()`), then emit `<li>inline(text)</li>`.
   The number itself is discarded, and every `<ol>` restarts at 1.
3. Fully matches `^- (.*)$`: the same with `<ul>`.
4. Anything else: `close()` first, then the first rule that applies:
   - `^# ` -> `<h1>inline(ln.slice(2))</h1>`
   - `^## Scores` (prefix, so `## Scores fake` from a multi-line summary also matches) ->
     `<figure>` + svg + `</figure><h2>Scores</h2>`. The SVG is inserted raw. **Every** matching line inserts the figure
     again (scenario `multiline-text`).
   - `^## ` -> `<h2>inline(ln.slice(3))</h2>`
   - `^### ` -> `<h3>inline(ln.slice(4))</h3>`
   - `ln.trim()` non-empty -> `<p>inline(ln)</p>`, else nothing. A blank line only closes the open table or list.
After the loop, `close()`. The output pieces are joined with `\n`. The page template, in one line with no newlines
except those inside the body:
```
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>{esc(P.name)}</title><style>body{font:16px/1.55 Overpass,Arial,sans-serif;color:#121418;max-width:1100px;margin:32px auto;padding:0 20px}h1{font-size:34px;line-height:1.1}h2{margin-top:36px;border-top:2px solid #121418;padding-top:12px}figure{margin:20px 0;overflow-x:auto}figure svg{display:block;max-width:{W > 1280 ? 'none' : '100%'};height:auto}table{border-collapse:collapse;width:100%;font-size:14px;margin:10px 0}th,td{border-bottom:1px solid #e4e6ea;padding:6px 8px;text-align:left;vertical-align:top}th{color:#5a606a}@media print{h2{break-before:auto}figure{break-inside:avoid}figure svg{max-width:100%}}</style></head><body>{body}</body></html>
```
`exports_ref.HTML_HEAD` holds it verbatim. The report has no script and no external resources (Overpass is named but
not loaded).

### 2.8 SVG

`exportSvg()` (3111) = `mapSVG(true, 1280)`. map.md section 5 specifies it byte for byte (`map_ref.export_svg`).
The file is the `svg` string alone, with no XML declaration. It still carries the live map's `data-k`, `data-lane`,
`class`, `role` and `tabindex="-1"` attributes, which map.md keeps for parity. Width `W` is 1280 at zoom ≤ 1 and grows
with zoom (13116 at zoom 12).

### 2.9 PNG (`svgToPng` 3112-3124)

Today:
1. Load the SVG into an `<img>` from `data:image/svg+xml;charset=utf-8,` + `encodeURIComponent(svg)`. A load error
   rejects, and `doExport` shows `Export failed.`. Inside an `<img>`, SVG can use only system fonts, not the page's
   Overpass web font, so today's PNG text is drawn in a system font (map.md 5.5, open question 1).
2. For `maxA` in `[1.2e8, 6.7e7, 1.67e7]` (canvas area limits: desktop, iOS 18+, older iOS):
   `k = max(.25, min(2, 16000 / w, sqrt(maxA / (w * h))))`. The canvas is `Math.round(w * k)` x `Math.round(h * k)`.
   It is filled `#fff`, scaled by `k`, and the image is drawn at `w x h`. Then `canvas.toBlob('image/png')`. If there is
   no 2D context, or the Blob is null, try the next `maxA`.
3. If all three fail, throw `Error('The map is too large to export as PNG at this zoom.')` with `code: 'too_big'`.

So the PNG is normally twice the SVG size (`1280 x H` -> `2560 x 2H`). It is never wider than 16000 px, and it keeps
area ≤ 1.2e8 px unless `k` hits the 0.25 floor.

Python:
- Rasterise `export_svg(...)` at `round(W * k) x round(H * k)` with `k = png_scale(W, H)` (`exports_ref.png_scale`,
  `maxA = 1.2e8`), on an opaque white background. Python has no browser canvas limit, so only the first limit applies.
- Raise `too_big` (message as above) when `round(W*k) * round(H*k) > 1.2e8`, which only happens at the 0.25 floor, or
  when the rasteriser fails for lack of memory or size. The page appends ` Zoom out, or export SVG.`.
- Rasteriser: not in the venv today. Candidates: `resvg-py` (wheels, no system libraries), `cairosvg` (needs libcairo),
  or headless Chrome (exact match to today, heavy). Pixel-identical output is not required, but the dimensions are.
  Font choice is open question 1.

### 2.10 Delivery (`saveFile` 3093-3100, `plainDownload` 3087-3092, `showOut` 3101-3110)

Today: `DL.save` on claude.ai (drop). Otherwise, when not on claude.ai, `plainDownload` and toast `Saved <name>`.
Otherwise, or if `plainDownload` throws, `showOut`.

`showOut`: `#doTitle` = filename.
- PNG: `#doBody` gets `<img class="outimg" alt="Beat map image" src="<blob url>">`, `#doNote` =
  `Downloads aren't available in this view. Right-click or long-press the image to save it.`, and `#doCopy` is hidden.
  The object URL is never revoked.
- Text kinds: a read-only `textarea.out` holding the data, `#doNote` =
  `Downloads aren't available in this view, so here is the file's content to copy.`, and `#doCopy` is shown.
- Then `#dlgOut.showModal()`.

Python version (recommended):
- `GET /api/projects/{pid}/export/{kind}?zoom=<z>&fic=<fid>&date=<text>`. `pid` may be `example`. The response is 200
  with the bytes, `Content-Type` (2.3), and `Content-Disposition: attachment; filename="<name>"`. The name is ASCII,
  but a `filename*` form does no harm. Also send the name in a header the page can read (for example `X-Filename`).
- Errors are JSON `{code, message}`: `not_analysed` (409), `too_big` (422), `gone` (404, project deleted),
  `bad_kind` (400), and `export_failed` (500).
- The page calls `fetch` (not a bare link) so it can map errors to the toasts in 2.2. It takes `res.blob()` and the
  name, then calls `plainDownload(name, blob)` and toasts `Saved <name>`. It falls back to `showOut` if the download
  throws. For `showOut`, text kinds need the text (`await blob.text()`), and PNG uses the Blob.
- Optional: a CLI (`python -m cbm export <project> --kind md --out FILE [--zoom Z --fic ID --date TEXT]`) that writes
  the same bytes, because "everything in Python" suggests the files should also be reachable without the page (open
  question 4).

### 2.11 JS value-to-text rules the port must emulate (all in `exports_ref.py`)

| JS | Rule | Python helper |
|---|---|---|
| `${v}` | `undefined` -> `undefined`, `null` -> `null`, numbers in JS form (`12`, `0.5`, `NaN`), arrays joined with `,` | `tpl`, `g(d, k)` (missing key = undefined) |
| `arr.join(sep)` / `L.join('\n')` | null/undefined elements -> `''` | `join_item`, `jl` |
| `Math.round(x)` | half up; `Math.round(null) = 0`; `Math.round(undefined) = NaN` | `jround`, `js_round` |
| `pct(v)` | `Math.round((v || 0) * 100) + '%'` | `pct` (map_ref) |
| truthiness | `''`, `0`, `NaN`, `null`, `undefined`, `false` are falsy | `truthy` |
| `esc` | `& < > " '` -> `&amp; &lt; &gt; &quot; &#39;` | `esc` (map_ref) |
| `trim` | JS whitespace set (includes `﻿`, excludes `\x1c-\x1f`) | `js_trim` |
| `.` in regex | excludes `\n \r    ` | `_DOT` |
| `str.slice` | UTF-16 code units | `to_js`/`from_js` |

---

## 3. Events

### 3.1 The document click dispatcher (3204-3238)

`t = ev.target.closest('button,[data-k],[data-lane],[data-tile]')`. Stop if there is none. The branches are tested in
this order, and the first match returns:

| # | Test | Emitted at | Action |
|---|---|---|---|
| 1 | `t.dataset.k` = `c|<eid>` or `f|<fid>|<eid>` | map stations 1960 (canon), 2013 (fic); hidden-beat ticks 1954, 1988 | `ui.sel = {t:'c', id}` or `{t:'f', fid, id}` (no `auto` flag). For `f`, also `ui.fic = fid`. Hide `#tip`, then `drawMap(); renderDetail(); revealSel()` |
| 2 | `t.dataset.lane` | lane heads 1972 (map) and 1973 (sticky heads copy) | `ui.fic = lane; render()` |
| 3 | `t.dataset.tile` | hero tiles 1855 | `ui.fic = tile; ui.tab = 'scores'; render()`, then `#tabs.scrollIntoView({behavior:'smooth', block:'start'})` |
| 4 | `t.dataset.goto` = `f|<fid>|<eid>` | detail strip match list 2143 | `ui.sel = {t:'f', fid, id}; ui.fic = fid; drawMap(); renderDetail(); revealSel()` |
| 5 | `t.dataset.laneToggle` (`data-lane-toggle`) | lane chips 1877 | `mutate(p => toggle id in p.hidden, {undo: false})`. **Python: toggle lane (no undo step)**, preferably as a single-id toggle (map.md open question 5) |
| 6 | `t.dataset.tab` and `t.closest('#tabs')` | tab buttons 316-320 | `ui.tab = tab`, `history.replaceState(null, '', '#' + tab)` (no history entry), `renderTab()` |
| 7 | `t.dataset.fic` | characters tab fic switcher 2228 | `ui.fic = fic; render()` |
| 8 | `t.dataset.dt` | story dialog tabs 345-346 (`paste`, `other`) | `setDsTab(dt)` 2734. `other` loads the other projects' fanfics (`loadOtherList` 2740). **Python: other-projects fanfic list** |
| 9 | `t.dataset.copy` (index into `#dsOtherList._list`) | 2743 | `ev.preventDefault()` (the button is inside a `<label>`), `copyFromOther(Number(i))` 2837. **Python: copy fanfic from another project (+ compare)** |
| 10 | `t.dataset.x` | export dialog 414-419 (`png svg html md csv json`) | `doExport(x)`. **Python: export** |
| 11 | `t.dataset.jact` + `t.dataset.jid` | job rows 2652 (`jbtn`) | `open`: `openJobs(false); openProject(job.pid)`. Anything else: `jobCmd(op, id)`. **Python: job command** |
| 12 | `t.dataset.etest` | engine dialog 2973 (`anthropic`), 2983 (`ollama`) | `testEngine(provider)` 3034. **Python: test engine** |
| 13 | `t.id === 'engRetry'` | engine dialog 2962 (only off claude.ai) | `t.disabled = true; t.textContent = 'Checking…'; await probeServer(true); renderEngBody(); render()`. **Python: config probe** |
| 14 | `t.dataset.act` | 3.2 | 3.2 |
| - | none of these | any other button | nothing (its own listener, if any, runs) |

The capture-phase listener on `#mapWrap` (3266) runs first. Right after a drag it swallows the click
(`stopPropagation` + `preventDefault`), so finishing a pan does not select a beat.

Invariant: story, event and job ids never contain `|`, because branches 1 and 4 split on it (`data-k` values are built
with `esc(id)` and read back from `dataset`, which unescapes them).

### 3.2 `data-act` table (3219-3237)

`sid = t.dataset.sid`.

| `data-act` | Emitted at | Extra attributes | Action today | Python call |
|---|---|---|---|---|
| `addfic` | 1857 (empty hero tile), 2172 (scores tab, no fics), 2270 (sources) | | `if (orig()) openStoryDlg('addfic')` | (on submit) add fanfic |
| `analyse` | 2050 (empty map: main button + `Quick analyse`), 2175 (scores tab, unanalysed fic), 2263 (sources card: main + `Quick analyse`) | `data-eng` (default engine or `quick`), `data-model` (default model, not on the quick button) | `enqueue('analyse', sid, {eng: data-eng || defEng(), model: data-model != null && data-eng !== 'quick' ? data-model : undefined})`. The engine shown on the button label is the one used. | enqueue analyse |
| `runopts` | 2050, 2263 | `data-kind="analyse"` | `openRunDlg(data-kind || 'analyse', sid)` 2914 | (on Go) enqueue |
| `realign` | 2175 (`Compare again`), 2263 | | `enqueue('compare', sid)` (default engine) | enqueue compare |
| `realignall` | 2270 (`Compare all again`, disabled unless a fic and the original are analysed) | | every fic with `an` -> `enqueue('compare', id, {quiet: true})` | enqueue compare xN |
| `queueall` | 2270 (`Analyse all not yet analysed (n)`, disabled when n = 0) | | `[orig, ...fics]` filtered to `x && !x.an && x.text.trim() && (P.sample || !pendingJob(P.id, x.id))` -> `enqueue('analyse', id, {quiet: true})` | enqueue analyse xN |
| `engines` | 333 (jobs panel `Engines…`), 438 (run dialog `Engine settings…`), 2266/2268 (sources lede links), 2781 (story dialog note) | | `openEngDlg()` 2938 (closes other dialogs except `dlgStory`/`dlgRun`) | get config / model lists |
| `jobs` | 2050 (`Show the queue`), 2263 (`Show in queue`), 2266 (lede link `queue`) | | `openJobs(true)` | |
| `edittext` | 2263 | | `openStoryDlg('edit', sid)` | (on submit) edit story |
| `removefic` | 2263 | | `confirmBox('Remove this fanfic?', '“<title>” and its analysis will be removed from this project. You can undo straight after.', 'Remove')`. If confirmed: when not the example, `jobCmd('cancelwhere', null, {pid, sid})`; then `mutate` removes the id from `ficIds` and deletes the story (undoable); toast `Removed. Undo is above the map.` | remove fanfic (Python also cancels its jobs) |
| `delproject` | 2270 (`Delete project`, or `Close example` on the example) | | `deleteProject()` 3060 (core.md 7.2) | delete project |
| `editbeat` | 2145 (canon detail `Edit beat`), 2157 (fic detail `Edit or rematch`) | `data-eid` | `openBeatDlg(sid, eid)` 2848 | (on save) save beat |
| `addbeat` | 2145, 2157 | `data-pos` (the selected beat's `pos`, a string) | `openBeatDlg(sid, null, pos)`. The new beat starts at `clamp(Number(pos) + 2, 0, 100)`, rounded | (on save) save beat |

`realignall` / `queueall` details: `p0 = P` is captured, and each `enqueue` runs only while `P === p0`, so switching
project stops the loop. After the loop, if `n > 0`, toast `<n> comparison(s)|analysis/analyses queued with <engDesc(defEng(), defModel(defEng()))>.`
The exact wording: `comparison`/`comparisons` and `analysis`/`analyses` by `n === 1`. Python can accept a batch
request, but must keep the count and the toast.

### 3.3 `data-jact` operations (job rows, `jbtn` 2652, row actions 2654-2662)

| op | Shown when | Label | Action |
|---|---|---|---|
| `cancel` | job live | `Stop` (running) / `Cancel` | `jobCmd('cancel', id)` |
| `now` | `waiting` | `Retry now` | `jobCmd('now', id)` |
| `retry` | `failed` or `cancelled` | `Retry` | `jobCmd('retry', id)` |
| `up` / `down` | queued/waiting, not first / not last of that list | `↑` / `↓` (aria-label `Move up` / `Move down`) | `jobCmd(op, id)` |
| `open` | `done` and its project is not the open one | `Open project` | `openJobs(false); openProject(job.pid)` (page only) |
| `remove` | not live | `Remove` | `jobCmd('remove', id)` |

Other ops sent by this area: `pause` (`#jpPause`, argument `!Q.paused`), `conc` (`#jpConc`, 1-3), `clear` (`#jpClear`),
`cancel` (`#jobStop`), and `cancelwhere` (`{pid, sid?}` from remove fanfic and delete project). queue.md specifies their
semantics. In Python they are all queue API calls.

### 3.4 Other `data-*` hooks (not click targets)

`data-jl="<sid>"` (story job status lines 2050, 2175; updated by `updJobDyn` 2705, class `bad` when it matches
`/^Last .* failed/`), `data-jdyn="<jobId>"` (job row live text 2665), and `data-auto` on `#dsEngSel` (follow the
default engine until the user picks one). `keepFocus` (2668) restores focus after a re-render by matching
`data-jact`+`data-jid`, or `data-act`+`data-sid`+`data-eng`. Keep these attribute names stable in the page.

### 3.5 Map interactions (3239-3284), all page

Constants: `ZMIN 0.5`, `ZMAX 12`, `ZSTOPS [0.5, 1, 1.5, 2, 3, 4, 6, 8, 12]` (793). `zoomTo` rounds to 3 decimals, ignores
changes under 1e-4, keeps the story position under `clientX` fixed, stores `localStorage['cbm:zoom']`, and re-picks an
auto selection (2073-2082; map.md).
- **Keyboard on a beat (3239):** Enter or Space on a `[data-k]` element -> `preventDefault`, synthetic bubbling click,
  then after the redraw focus the element with the same `data-k`.
- **Wheel (3244-3249):** only with Ctrl or Cmd held and `mapReady()`. Then `preventDefault`. `dy` = `deltaY`, x16 for
  `deltaMode 1` (lines), x400 for `deltaMode 2` (pages). Factor `exp(-clamp(dy, -200, 200) * 0.0025)`. Plain wheel
  scrolling is left to the browser.
- **`zoomBy(f, x)` (3243):** multiplies the pending factor `zAcc` and remembers `x`. Once per animation frame it computes
  `t = clamp(ui.zoom * zAcc, ZMIN, ZMAX)`, calls `zoomTo(t, x)`, then sets `zAcc = t / ui.zoom`. That keeps whatever
  rounding did not apply, so many small wheel steps still add up.
- **Scroll (3250):** `updHeads()`. The sticky lane-name strip `.mapheads.on` shows once `scrollLeft > 4`.
- **Touch pinch (3252-3256, 3268-3271):** touch pointers are tracked by id. When a second touch lands and the map is
  ready: `pinch = {d: distance || 1, z: ui.zoom}`. On move with two touches: `zAcc = 1;
  zoomBy(pinch.z * d / pinch.d / ui.zoom, midpointX)`. `touch-action: pan-x pan-y` on `.mapwrap` (CSS 208) keeps
  one-finger panning native and stops the browser's own pinch zoom.
- **Mouse/pen drag-pan (3258-3263, 3272-3276):** left button only, and only when the map overflows
  (`scrollWidth > clientWidth + 2`). The drag starts after more than 5 px of horizontal movement: pointer capture, class
  `dragging` (`cursor: grabbing; user-select: none`), tooltip hidden. Then `scrollLeft = startScroll - dx`. On
  `pointerup`/`pointercancel`: release capture, remove `dragging`, and set `justDragged` for one tick, which the capture
  click listener uses. `.mapwrap.pan` (`cursor: grab`) is set by `drawMap` when the map is wider than the view.
- **Tooltip (3277-3283):** for non-touch pointers over a `[data-k]`: `#tip.innerHTML = tipFor(k)` (2722-2728, map.md).
  It is placed at the cursor +14/+16 px, and flipped left or up (−width−14 / −height−12) to stay 8 px inside the
  viewport. Hidden on touch, outside beats, while dragging, on `pointerleave` (3284), and on a beat click.

### 3.6 Keyboard shortcuts (3336-3346)

`typing` = the focused element is `INPUT`, `TEXTAREA` or `SELECT`, or any `dialog[open]` exists.
1. Ctrl/Cmd + `z` (any case) without Shift, and not typing: `preventDefault`, `undo()`. There is no redo shortcut.
   Inside text fields the browser's own undo applies. **Python: undo (per client, core.md 6.5).**
2. Otherwise stop if typing, if Ctrl, Cmd or Alt is held, if the map is not ready, or if focus is inside `#jobsPanel`.
3. Zoom anchor `ax` = the horizontal centre of the focused map beat (`#mapWrap [data-k]`), if any. Otherwise the view centre.
4. `+` or `=` -> `zoomStep(1, ax)`. `-` or `_` -> `zoomStep(-1, ax)`. `0` -> `zoomTo(1)` and `scrollLeft = 0`. Each
   calls `preventDefault`.
Other keys: Escape in `#jobsPanel` closes it (3303). Escape in a `<dialog>` is the browser's native close. Enter in
`#pname` commits (3287). Enter in dialog inputs runs the main action (3318).

### 3.7 Window and document listeners

`beforeunload` (3320, drop), `visibilitychange` (3321, page: flush), `hashchange` (3347, page), the two ResizeObservers
(3349-3352, page), and `document.fonts.ready` (3353, page). The boot code (`start` 3356-3378, core.md 8) also reads
`location.hash` into `ui.tab` (the same five names) and starts a 60 s `probeServer` timer.

---

## 4. Markup and CSS (1-456)

### 4.1 Head (1-10)

`lang="en"`, UTF-8, viewport `width=device-width, initial-scale=1`, title `Canon Beat Mapper`. `<meta name="claude:search">`
(drop/harmless). Google Fonts: preconnect to `fonts.googleapis.com` and `fonts.gstatic.com` (crossorigin), and the
stylesheet `https://fonts.googleapis.com/css2?family=Overpass:wght@400;600;800&display=swap`.

### 4.2 Page regions and ids

| Region | Lines | Ids and notes |
|---|---|---|
| Header bar | 264-277 | brand SVG (inline, decorative); `#projSel` (select, class `proj`, label `.sr` "Project"); buttons `#bNew` `New project`, `#bOpen` `Open file`, `#bSave` `Save file`, `#bExport` `Export` (primary), `#bJobs` `Jobs` with `#jobsBadge` (hidden, class `badge idle`; `aria-controls="jobsPanel" aria-expanded`); `#openFile` (hidden file input, `accept=".json,application/json"`); `#status` (`role=status`, initial text `Starting…`) |
| Head | 278-286 | `#pname` (textarea, `rows=1`, `maxlength=90`, no autocomplete or spellcheck, auto-height); `#finding` (initial `Loading the example project…`); `#sampleNote` (hidden; text: "Example project: the original is a summary of Shakespeare's play and the three fanfics and their analyses are samples written for this page. Edit anything to start your own copy."); `#tiles` (class `tiles`, `one` toggled at 1859) |
| Map section | 290-311 | `#mapTitle` (sr-only h2 "Beat map"); `#legend`; zoom group (`role=group`, `aria-label="Timeline zoom"`): `#zOut` `−` (aria "Zoom out: fewer, bigger beats", title "Zoom out (−)"), `#zRange` (range min -1, max 3.585, step 0.01, value 0, `aria-describedby=zLvl`), `#zIn` `+` (aria "Zoom in: more detail", title "Zoom in (+)"), `#zFit` `Fit` (title "Fit the whole story (0)"), `#zLvl` (`aria-live=polite`); `#bUndo` `Undo` (disabled initially); `#bAddFic` `Add fanfic` (primary); `#laneChips`; `#mapWrap` (map container; `#map` svg and `#mapHeads` are generated); `#detail` (`aria-live=polite`) |
| Tabs | 313-324 | `#tabs` (`role=tablist`) with buttons `#t-scores` Scores, `#t-matrix` Beat matrix, `#t-characters` Characters, `#t-analysis` Analysis, `#t-sources` Sources (each `role=tab`, `data-tab`); `#tabBody` (`role=tabpanel`) |
| Job pill | 326 | `#job` (hidden, `role=status`): `#jobL` (label), `#jobOpen` `Jobs`, `#jobStop` `Stop` (`data-jid` set at run time), `#jobS` (sub-status), `#jobPb` (indeterminate bar) |
| Jobs panel | 327-337 | `#jobsPanel` (aside, hidden, labelled by `#jpTitle` "Analysis queue"); `#jpClose` `Close`; `#jpPause` `Pause queue` (becomes `Resume queue`, `aria-pressed`); `#jpConc` (select 1/2/3, label "Run at once"); `#jpClear` `Clear finished`; a `data-act="engines"` button `Engines…`; `#jpNote`; `#jpList` (ol) |
| Toast, tooltip | 338-339 | `#toast` (hidden, `role=status`, class `err` for errors, 2.8 s / 6.5 s); `#tip` (hidden, `pointer-events: none`) |

### 4.3 Dialogs

Every dialog is `<dialog><form method="dialog">`. Buttons with `value="cancel"` (or `no`/`yes` in the confirm dialog)
and `type=submit` close the dialog natively, many with `formnovalidate`. The submit listeners let those through and
`preventDefault` everything else (3.2, 1.2).

| Dialog | Lines | Fields and buttons |
|---|---|---|
| `#dlgStory` / `#fStory` | 341-373 | title `#dsTitle` (`Add a fanfic` / `New comparison project` / `Edit “…”`); header Close (cancel). Tabs `#dsTabs` (`data-dt="paste"` "Paste or load text", `data-dt="other"` "From another project"; shown only in addfic mode). Paste pane `#dsPaste`: `#dsNameRow` > `#dsName` (maxlength 90, placeholder "e.g. My canon vs. three AUs"; newproject only); `#dsTitleLbl` ("Fanfic title" / "Original title") > `#dsStoryTitle` (maxlength 120, required); `#dsAuthor` (maxlength 80, "optional"); `#dsText` (textarea, no spellcheck; hint "paste the story, a chapter, or a plot summary. Drop a .txt, .md or .html file here too."); `#dsLoad` `Load file` + `#dsFile` (hidden; `accept=".txt,.md,.markdown,.html,.htm,text/plain,text/html,text/markdown"`); `#dsWc` (`0 words`); `#dsEngSel` "Analyse with"; `#dsModel` "Model"; `#dsDeep` checkbox "Deep read: more beats, down to small details (slower)"; `#dsEngNote`. Other pane `#dsOther` (hidden): note "Copy a fanfic, with its text and beat analysis, from another of your projects. It is then compared with this project's original."; `#dsOtherList`. Footer: Cancel (cancel), `#dsSave` `Save without analysing`, `#dsGo` `Save and analyse` (labels change per mode, 2791-2792) |
| `#dlgBeat` / `#fBeat` | 375-398 | `#dbTitle` (`Edit beat`/`Edit canon beat`/`Edit or rematch beat`/`Add a beat`); `#dbLabel` (maxlength 70, required); `#dbSum` (textarea, maxlength 400, min-height 90px); `#dbWeight` (`major` "Major beat", `minor` "Minor beat", `detail` "Small detail"); `#dbFn` (options from `FNS` + the beat's own fn); `#dbPos` (range 0-100 step 1) with `#dbPosOut` (`50%`); `#dbMatchBox` > `#dbMatch` ("Matches canon beat"; first option "None: new in this fic") and `#dbRel` (`same` "Same beat", `altered` "Altered", `inverted` "Inverted"); `#dbNoteRow` > `#dbNote` (maxlength 160). Footer: `#dbDel` `Delete beat` (danger, hidden for new beats), Cancel, `#dbOk` `Save beat` |
| `#dlgConfirm` | 400-406 | `#dcTitle` (default "Are you sure?"), `#dcMsg`, buttons `value="no"` Cancel and `value="yes"` `#dcYes` (label set per use). `confirmBox` (2731) resolves `returnValue === 'yes'` on close (Escape -> false) |
| `#dlgExport` | 408-423 | note (line 412, see 2.1); `#xList` with six `data-x` buttons: `png` "Timeline image" / "PNG, for slides and posts"; `svg` "Timeline vector" / "SVG, sharp at any size"; `html` "Full report" / "HTML with graph and tables; prints to PDF"; `md` "Report text" / "Markdown, for docs and forums"; `csv` "Beat matrix" / "CSV for spreadsheets"; `json` "Project file" / "JSON, opens again here" |
| `#dlgRun` / `#fRun` | 425-440 | `#drTitle` (`Analyse “…”`/`Compare “…”`); `#drLede`; `#drEng` "Engine"; `#drModel` "Model"; `#drDeepRow` > `#drDeep` (deep read; analyse only); `#drRemember` (checked) "Use this engine by default"; `#drNote`. Footer: `data-act="engines"` `Engine settings…`, Cancel, `#drGo` (`Add to queue`, or `Run now` for quick) |
| `#dlgEng` / `#fEng` | 442-448 | `autocomplete=off`; `#engBody` (generated by `renderEngBody` 2952: `#esApi`, `#eaKey`, `#eaClear`, `#eaModel` + `#eaModels`, `#eaEffort`, `data-etest="anthropic"`, `#etAnthropic`, `#esOll`, `#eoHost`, `#eoModel` + `#eoModels`, `#eoCtx` (2048-1048576 step 1024), `#eoConc` (1-8), `#eoKey`, `#eoClear`, `data-etest="ollama"`, `#etOllama`, `#engFile`, `#engRetry`; llm.md owns them); footer `#engMsg` (`role=status`), Close, `#engSave` `Save to .env` |
| `#dlgOut` | 450-456 | `#doTitle`, `#doNote`, `#doBody`, `#doCopy` `Copy` (2.10) |

### 4.4 Ids generated by JS

`#map` (live SVG), `#mapHeads` (sticky lane heads), and the engine-form ids listed under `#dlgEng`.
`#xList`, `#mapTitle`, `#jpTitle` and `#t-*` are never queried by JS. They are labels and ARIA targets only.

### 4.5 CSS classes toggled by JS

`body.has-pill` (pads the page; moves the toast up), `.tiles.one`, `.mapwrap.pan`, `.mapwrap.dragging`, `.mapheads.on`,
`.badge.idle`, `.jline.bad`, `.toast.err`, `.jrow.<status>` (`running`/`failed` styled), and `.jbar.ind` (indeterminate).
Attributes that CSS styles: `[hidden]` (forced `display:none`), `.chip[aria-pressed]`, `.tab[aria-selected]`, and
`.seg-ctl button[aria-pressed]`.

### 4.6 CSS facts the display relies on

- Colour tokens (18-23) use `light-dark()` with `color-scheme: light dark`. `:root[data-theme=light|dark]` forces one
  scheme, but nothing in the JS sets `data-theme`. The live map uses `var(--same)` and so on. The export uses fixed
  colours (`PAL_EXP`, map.md). The hero band overrides the relation colours to the dark palette (line 34).
- Relation colours: `--same` blue, `--alt` amber, `--inv` rose, `--om` grey, and `ink` for new beats. The legend, chips
  (`.rel` 101-104) and tiles depend on them.
- Breakpoints: 900 px (single-column head, detail and tabs) and 600 px (header bar as a 2-column grid, compact tables).
  `prefers-reduced-motion` stops the progress-bar animations and the sticky-head fade.
- Font: Overpass 400/600/800, falling back to "Segoe UI" and system-ui. The map text uses `Overpass, Arial, sans-serif`.

### 4.7 What the Python server must provide for the page

It serves `index.html` (today with `Content-Type: text/html; charset=utf-8`, `Cache-Control: no-cache`, `nosniff`,
`Referrer-Policy: no-referrer`, `X-Frame-Options: DENY`). Its CSP (server.mjs 42-43) must keep `img-src 'self' data: blob:`
(the PNG preview in `showOut` and any page-side rasterising), `style-src` and `font-src` for Google Fonts (or 'self' if
the font is bundled), and `connect-src 'self'` (export fetches and the API).

### 4.8 Markup and texts that describe browser-only behaviour (change in the Python version)

Line numbers outside 1-456 belong to other areas and are listed so nothing is missed: `#dlgEng` `Save to .env` (446;
still true if Python keeps `.env`), `#jpNote` (text set at 2699: "The queue is kept in this browser…" / "This queue lasts
only while the page is open." / "Another tab is running it."; Python: the queue runs in the Python program and survives
reloads), `#doNote` "Downloads aren't available in this view" (453; only for the fallback), the sources-tab engine note
that mentions "open this page on claude.ai" (2268), and the enqueue toast "run npm start, then open http://localhost:8787"
(2362).

---

## 5. Dropped browser machinery in this area and its Python equivalent

| Dropped | Behaviour it provided | Python equivalent |
|---|---|---|
| `DL` branch of `saveFile` | downloads inside the claude.ai frame, with `declined`/`rate_limited` toasts | the HTTP download from Python; plain browser download |
| `window.claude` test in `saveFile` | forced the copy dialog on claude.ai | none; `showOut` remains as a fallback only |
| `beforeunload` guard | warned before closing a tab whose in-memory queue would be lost | jobs run and persist in Python (queue.md); closing the page loses nothing |
| `visibilitychange` -> `flushSave` (kept, smaller) | unsaved edits written before the tab hides | edits are sent as they happen. The page only needs to flush edits it is still holding back (debounced text fields, if any) |
| Exports built from in-memory `P` | an export included the tab's unsaved edits | the page awaits its pending edit acknowledgements, then requests the export |
| Canvas `svgToPng` with iOS area fallbacks | PNG within browser canvas limits | server-side rasteriser with the same scale rule and a `too_big` error |
| `<meta name="claude:search">` | claude.ai listing text | none needed |

---

## 6. Page needs (data and API calls the display code in this area needs from Python)

1. **Export**: `kind` in `png|svg|html|md|csv|json`, `pid` (including `example`), `zoom` (page `ui.zoom`), `fic`
   (page `ui.fic`), and `date` (page `toLocaleDateString()`). Returns bytes, `Content-Type` and the file name.
   Errors: `{code, message}` with `not_analysed`, `too_big` (message used in the toast), `gone`, `bad_kind`,
   `export_failed`. The CSV and Markdown must cover all fanfics, and the figure only the visible lanes.
2. **Import project file** (`#openFile`): upload the file's text. Returns the new or re-id'd project, or one of the two
   errors `That file is not a project file.` / `That file is not a Canon Beat Mapper project.` (core.md 7.3, storage.md 3.2).
3. **Open project** (`#projSel`, job `open`): the project with `rev`, scores per fic (`overall`, `counts`, `status`,
   `best`, `div` id, `kept`, `total`, `order`, `motives`, `chars`), and the alignment of each fic beat to canon beats
   (`al.beats`, `al.omitted`). The click handlers (`data-k`, `data-goto`), the tooltip (`tipFor`: `REL` verbs,
   `canonNum`, notes) and keyboard selection use all of these locally, with no request per frame.
4. **Edits**: rename (`#pname`), toggle lane hidden (no undo step; preferably toggle one id), undo (`#bUndo`,
   Ctrl/Cmd+Z; per client), add fanfic / new project / edit story (`#dsSave`, `#dsGo`), copy fanfic from another project
   (`data-copy`), save beat / delete beat (`#dbOk`, `#fBeat` submit, `#dbDel`), remove fanfic (`removefic`), and delete
   project (`delproject`). Each returns the new `rev` and data, or an error code mapped to the existing toasts.
5. **Other projects' fanfics** for `#dsOther` (`setDsTab('other')`).
6. **Queue**: enqueue `analyse`/`compare` with `eng`, `model`, `deep` (`data-act="analyse"`, `realign`, `runopts` ->
   `#drGo`, `#dsGo`), a batch form or a count for `realignall`/`queueall`, and the job commands `cancel`, `now`, `retry`,
   `up`, `down`, `remove`, `clear`, `pause`, `conc` and `cancelwhere`. The queue state (jobs, `paused`, `conc`) is
   pushed to the page for the pill, badge and panel.
7. **Engines**: config probe (`#engRetry`, boot, every 60 s), model lists per engine (`#dsEngSel`/`#drEng` change),
   save settings (`#engSave`, Enter in `#fEng`), and test an engine (`data-etest`).
8. **Change feed** (SSE/WebSocket): project changed or deleted, list changed, jobs changed (queue.md, storage.md).
9. **Static page** with the headers and CSP of 4.7.

The page keeps for itself: `ui.zoom` (localStorage `cbm:zoom`), `ui.fic`, `ui.sel`, `ui.tab` (URL hash), tooltip,
pan/pinch state, dialog state, and the default engine/model choice if it stays in localStorage (llm.md / queue.md decide).

---

## 7. Invariants (must hold in the port)

1. Export bytes for csv, md, html and json are byte-identical to today's for the same project, zoom, fic and date text
   (`test_exports_ref.py`). The svg/png figure follows map.md.
2. Non-JSON exports are refused while the original has no analysis. JSON export always works.
3. File names come from `slug(name)` plus the fixed suffixes, and are ASCII.
4. CSV/MD list every fanfic in `ficIds` order, hidden or not. The figure draws only the visible lanes.
5. CSV quoting only on `"`, `,` or `\n`. Fields are joined by `,`, lines by `\n`, with no BOM, no trailing newline, and
   one empty line before the Similarity row.
6. JS rounding (half up) everywhere a position or percentage is printed.
7. Lone surrogates: U+FFFD in text files, `\udxxx` in the project JSON.
8. Story, event and job ids contain no `|` (the click dispatcher splits `data-k` and `data-goto` on it).
9. Lane toggling never adds an undo step. Renaming, removing a fanfic and beat edits do.
10. Pressing Enter in a dialog text input never closes the dialog through the header Close button.
11. Ctrl/Cmd+Z undoes only when no field is focused and no dialog is open. Zoom keys never fire while typing, with
    modifiers, inside the jobs panel, or before the original is analysed.

---

## 8. Port risks (easy to lose or get wrong)

1. **`csv` module**: Python's writer quotes on `\r` and uses `\r\n` line endings by default. Write cells by hand
   (`csv_cell`).
2. **Rounding**: `round(2.5) == 2` in Python, but JS prints `3` for positions. The same applies to `pct` (scenario
   `rounding-halves`).
3. **`Array.join` vs template literals**: a null item in `L` is an empty line, while a null inside `${}` prints `null`.
   A missing key prints `undefined`. Python's f-strings print `None`.
4. **Multi-line text** inside a Markdown item: the HTML converter works on lines of the joined text. A summary line
   starting with `1. `, `- `, `# `, `| ` or `## Scores` becomes a list, heading, table, or a **second figure**
   (scenario `multiline-text`).
5. **HTML escaping**: `html.escape` writes `&#x27;`, but the page uses `&#39;`. The `**`/`*` substitutions run after
   escaping.
6. **Regex `.`** differs (`\r`, ` `, ` `), and so does `$` (Python's `$` also matches before a final `\n`).
   Use `fullmatch` or `\Z`.
7. **`slice` on UTF-16 units** in the table converter, and lone surrogates (scenarios `table-line-ends-in-emoji`,
   `lone-surrogate`).
8. **JSON numbers**: `12.0` must print `12`. NaN must not raise (it becomes `null`).
9. **Story key order** in the project file for numeric ids.
10. **Date**: `toLocaleDateString()` is the browser's locale and time zone. A server-side date would change the files
    unless the page sends its text.
11. **Exports must not see stale data**: the page must wait for its pending edits before requesting a file. Today the
    export reads in-memory state.
12. **`zoom` and `fic` are per tab** (localStorage/UI). Do not store them in the project, or tabs would fight. Pass them
    with the request.
13. **PNG fonts and size**: rasterisers differ in font fallback. Keep the dimensions rule (`png_scale`) and the
    `too_big` message.
14. **Dangling and split matches** are silently absent from CSV and Markdown but counted in scores. Do not "fix" this
    in the port without a decision.
15. **Click-dispatch order** matters. A button with several `data-*` hooks is handled by the first branch only, and
    `data-copy` needs `preventDefault` because it sits inside a `<label>`.
16. **The drag suppressor** listens in the capture phase. If it is moved to bubble, a pan selects a beat.
17. **Wheel listener** must stay `passive: false`, or Ctrl+wheel zooms the whole page.

---

## 9. Tests to keep or add

- `exports-harness/test_exports_ref.py` against the production module (swap the import). Regenerate the goldens with
  `node golden.mjs` if index.html changes before the port lands (the loader checks the line anchors).
- With production text widths (`TableMeasure`, map.md), compare HTML only through its SVG part: run map.md's tests for
  the figure, and these tests with `fake_measure` for everything else.
- PNG: dimensions equal `round(W*k) x round(H*k)` for zoom 0.5, 1 and 12. `too_big` when forced. White, opaque background.
- API: `not_analysed` for each map-based kind on an unanalysed project, JSON allowed. `example` exportable. Correct
  `Content-Type` and file name for each kind.
- Page e2e (browser): each `data-act`, `data-jact`, `data-x` and button id in 1.2 and 3.1-3.3 triggers the documented
  request. The shortcuts in 3.6 work, and are suppressed in the cases listed. Drag-pan does not select. Ctrl+wheel and
  pinch zoom around the pointer.

---

## 10. Open questions

1. PNG: rasterise in Python (which library: resvg-py, cairosvg, headless Chrome) and with which font (system sans like
   today, or bundled Overpass)? Should the page keep `svgToPng` as a fallback when the server has no rasteriser?
2. Date in reports: always take the page's `toLocaleDateString()` text (exact parity), or have the server format it?
3. `showOut`/`#dlgOut`: keep it as a fallback for failed downloads, or drop it with the claude.ai parts?
4. Should Python also offer exports outside the page (CLI command or an exports folder)? If so, which default zoom, fic
   and date?
5. Should Python fix the known oddities (unescaped `|` in titles in Markdown tables, `## Scores` inside summaries adding
   a figure, dangling matches missing from reports), or keep them for parity? This spec keeps them.
6. Overpass: keep loading it from Google Fonts (needs network and CSP entries), or bundle it with the Python server so
   the page works offline? The live map's label fitting depends on the font.
