# Map spec: hero, legend, lane chips, beat map (live and export), zoom, selection

Source: `/home/user/fanfic_fix2/index.html` lines 1811-2125 (rendering), plus the helpers and event wiring they use
(477-499, 793-800, 1803, 2675-2679, 2722-2728, 3111, 3204-3353). Line numbers below are index.html lines.

Decision this spec follows: Python owns the exported map (SVG file, the PNG made from it, the figure in the HTML
report) and must produce **exactly** what `mapSVG(true, 1280)` produces today. The live, interactive map stays page
JavaScript (it redraws on every wheel/pinch frame, selection and resize; a server round trip per frame is not
workable), so `mapSVG` and its geometry helpers exist on both sides and are parity-tested.

Verified reference material (all under `/tmp/claude-0/s/774633803909/scratchpad/py/spec/map-harness/`):

| File | What it is |
|---|---|
| `map_ref.py` | Reference Python port of `mapSVG` (both modes), `finding`, `fitText`, `spread`, `selTier`, `pickDefault`, `validSel`, a JS number formatter and the table-based text measurer. Byte-identical to Chrome on all 19 scenarios. Port from it. |
| `test_map_ref.py` | `python3 test_map_ref.py` (or pytest). Checks map_ref against the fixtures: replayed Chrome widths 19/19, fake widths 19/19, metrics-table widths 18/19 (the miss is a Cyrillic/CJK/emoji label, 0.2 px). |
| `golden-map.json` | Per scenario: the input project, `zoom`, `fic`, `sel`, `availW`, Chrome's output (`expected`), every `tw()` call Chrome made `[size, weight, text, width]`, and the output with a deterministic fake measurer (`expectedFake`). |
| `overpass-metrics.json` | Chrome `measureText` widths of Overpass (web font loaded) for the six size/weight pairs the map uses: per-character advance for 1753 characters and 3300+ kerning pairs per pair. This is the production text measurer's data. |
| `scenarios.js` | The 19 scenarios (16 export, 3 live-map). |
| `chrome-golden.py`, `chrome-metrics.py` | Regenerate the Chrome data (headless `google-chrome`, needs fonts.googleapis.com). They run a patched **copy** of index.html in a temp dir. |
| `load.mjs`, `replay.mjs` | Node sandbox that runs the real index.html code with an injected `tw`; `node replay.mjs` re-checks the sandbox against Chrome (19/19) and rewrites `golden-map.json`. Use it for property/fuzz tests (random projects, `fakeMeasure`). |

---

## 1. Classification

| Name | Lines | Class | Notes |
|---|---|---|---|
| `render` | 1812-1820 | page | Orchestrates one full redraw. `computeAll()` inside it is replaced by scores sent from Python (scoring spec). |
| `renderProjSel` | 1821-1828 | page | Needs the project list from Python. |
| `finding` | 1829-1840 | both | Python is the source of truth (export title line, Markdown/HTML "Finding:"). The page shows the string Python sends. |
| `SEGS`, `segBar` | 1841-1842 | page | Also used by `tabScores` (2178). |
| `fitName` | 1843 | page | Auto-height of the name textarea. |
| `renderHero` | 1844-1861 | page | Needs scores and per-story job state. |
| `legendSvg`, `renderLegend` | 1862-1874 | page | The live legend above the map. (The export draws its own legend inside `mapSVG`.) |
| `renderLaneChips` | 1875-1878 | page | Toggling sends an edit (`hidden`) to Python. |
| `PAL_EXP` | 1881 | python | Export colours. The page needs it only if it keeps the `exp` branch of `mapSVG` (it should not need to). |
| `rad`, `tierOf`, `thrOf`, `LVL`, `spread`, `ficShown` | 1882-1897 | both | Geometry/semantic zoom shared by live map and export. Python is source of truth for the export; the page copy must stay identical (same parity tests). |
| `mapSVG` | 1898-2043 | both | Python: `exp = true` branch (export). Page: `exp = false` branch (live map). One function with a flag today; see section 4. |
| `mapReady` | 2044 | page | Python export has the same precondition (section 5.6). |
| `drawMap`, `updHeads`, `updZoomUi`, `zoomTo`, `zoomStep`, `revealSel` | 2045-2108 | page | Interactive map. |
| `selTier`, `pickDefault`, `validSel` | 2089-2096, 2111-2125 | page | Selection is per-tab UI state; the export ignores selection. (`map_ref.py` has ports, used only by the live-mode tests.) |
| `REL` | 478-484 | both | Labels, verbs and colour keys; Python source of truth. |
| `relChip` | 485 | page | Detail strip and tabs. |
| `mctx` | 486 | page | Canvas 2D context used for measuring. Python replaces it with `overpass-metrics.json`. |
| `tw`, `fitText` | 487-493 | both | Page: canvas measure. Python: metrics table (section 3). |
| `FNS` | 477 | both | Not used by rendering (core spec). |
| `CH`, `EV`, `DT`, `byPos`, `AL` | 496-506 | python | Example-project builders; not used by rendering (core spec 4.1). |
| `ZMIN`, `ZMAX` | 793 | both | Page zoom limits; Python clamps the export `zoom` argument to `[0.5, 12]`. |
| `ZSTOPS` | 793 | page | Zoom button stops. |
| `canonNum` | 1803 | both | Scoring area; used by `finding` and fic station numbers. |
| `orig`, `fics`, `visFics` | 798-800 | both | `visFics` decides which lanes the export draws. |
| `tipFor` | 2722-2728 | page | Map tooltip (toast and tooltip area, used only by the map). |
| map event wiring: click (3205-3210), Enter/Space (3239), `zoomBy` (3243), wheel (3244-3249), scroll (3250), pointer pan/pinch/tooltip (3251-3284, `endPtr` 3261), name field (3286-3288), zoom controls (3304-3307), keys (3336-3346), `ResizeObserver`s (3348-3352), `document.fonts.ready` (3353) | | page | Section 6. |
| `exportSvg` | 3111 | python | `mapSVG(true, 1280)`; owned by the exports spec, specified here (section 5). |

Nothing in this area is `drop`: the browser-only pieces it uses (canvas measuring, `localStorage` zoom, the
ResizeObserver) stay in the page, and the one that moves (`mctx` measuring for the export) is replaced by the metrics
table.

---

## 2. Shared data the map reads

Project `P` (core spec 3.1): `name`, `sample`, `originalId`, `ficIds` (lane order), `hidden` (fic ids whose lanes
are not drawn), `stories`. Story: `id`, `title`, `an`, `al`.

- `an.events[]`: `{id, pos (number 0-100, may be fractional), weight ('major'|'minor'|'detail'), fn, title, summary, ...}`.
  **Canon beat numbers are array order + 1** (`canonNum` uses the first index with that id; `mapSVG`'s own `num`
  map uses the last index, which only differs with duplicate ids). Events are normally sorted by `pos` but nothing
  here relies on it.
- `al.beats[ficEventId] = {o: canonEventId|null, rel: 'same'|'altered'|'inverted'|'new', sim, note}`; `al.stale`
  (truthy = needs comparing again).
- Scores `SC[fid] = scoreFic(orig, fic)` (1768-1801, scoring spec): the map uses `overall`, `status`
  (`{canonEventId: 'same'|'altered'|'inverted'}`; missing = dropped), and `finding` also `kept`, `total`, `counts`,
  `div`. `SC[fid]` is `null` when the fic has no `an`/`al` or `al.stale`.
- Selection `ui.sel`: `{t: 'c', id, auto?}` (canon beat) or `{t: 'f', fid, id}` (fic beat). `auto: true` = picked by
  `pickDefault`, not by the user (never dims the map).
- `ui.fic`: the "current" fanfic (bold lane title; detail tab). `render()` sets it to the first fic when null or gone.
- `ui.zoom` in `[0.5, 12]`, saved per browser in `localStorage['cbm:zoom']`.

Invariants the renderer assumes (keep them in Python validation): `pos` is a finite number; `weight` is one of the
three values (anything else renders as minor); `rel` of a matched beat is `same`/`altered`/`inverted` (otherwise
`REL[rel]` is undefined and JS throws); event ids contain no `|` (the page splits `data-k` on `|`); titles are
strings (JS would print `undefined`).

---

## 3. Text measurement: `tw`, `fitText` (486-493)

```js
const tw = (s, size = 13, wt = 600) => { mctx.font = `${wt} ${size}px Overpass, Arial, sans-serif`; return mctx.measureText(s).width; };
const fitText = (s, max, size = 13, wt = 600) => {
  s = String(s || ''); if (tw(s, size, wt) <= max) return s;
  let lo = 0, hi = s.length;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (tw(s.slice(0, mid) + '…', size, wt) <= max) lo = mid; else hi = mid - 1; }
  return lo > 1 ? s.slice(0, lo).trimEnd() + '…' : '';
};
```

- `fitText` returns `s` unchanged if it fits; otherwise the longest prefix (binary search over **UTF-16 code
  units**) that fits with `…` (U+2026) appended, with JS `trimEnd()` applied to the prefix before the `…`; and `''`
  when 1 or 0 units would remain (the caller then skips the label). The `…` is measured as part of the candidate but
  trailing spaces are trimmed only after the test (so the result can be slightly narrower than `max`).
- Widths are measured with the **Overpass web font** (Google Fonts, weights 400/600/800, loaded by the page's
  `<link>` at line 10). Chrome canvas `measureText` applies kerning, so a string is not the sum of its characters
  (`AV` = 16.640 px at 600/13 px, `A` + `V` = 17.888).
- Calls the map makes (size, weight): `(15, 800)` original title and bold lane title; `(15, 600)` other lane titles;
  `(13, 600)` major canon labels and, below zoom 1.5, "new" fic labels; `(13, 400)` minor canon labels and the export
  legend; `(12, 600)` / `(12, 400)` detail canon labels (`12/400`) and fic labels from zoom 1.5. Exactly the six
  pairs in `overpass-metrics.json`.

### 3.1 Python `tw` (production)

Use `TableMeasure` from `map_ref.py` with `overpass-metrics.json`:

1. Treat the string as UTF-16 code units.
2. For each unit left to right: a valid surrogate pair adds `size * 1.2477` (emoji fallback measured in Chrome/Linux)
   and resets the kerning context; a character in `adv` adds `adv[ch]`, then, if the previous unit was a table
   character, `kern.get(prev + ch, 0)`; a lone surrogate or other missing character adds `probe['\ufffd']` (the
   Chrome width of U+FFFD stored in the same file: `adv` has no U+FFFD, as Overpass lacks the glyph), except East
   Asian Wide/Fullwidth characters which add `size` (1 em); missing characters reset the kerning context.
3. Sum in Python floats in exactly that order (advance first, then the pair adjustment).

Measured accuracy against Chrome: 286 of 288 Latin strings in the fixtures bit-identical, the other two within
5e-5 px; on whole exports 18 of 19 scenarios byte-identical; the 19th differs by 0.2 px in one label's `x` because the
label mixes Cyrillic, CJK and an emoji (system fallback fonts; Cyrillic has no kerning pairs in the table). Accept
that for non-Latin scripts (open question 3).

Why this matters beyond truncation: the measured width also lands in the SVG as numbers, so a measurer that is "close"
changes bytes:
- canon and fic labels near the ends are clamped: `x = clamp(it.x, w/2 + 2, W - w/2 - 2)` (canon) and
  `clamp(it.x, x0 + w/2 - 20, W - w/2 - 2)` (fic), with `w = tw(txt) + 10`, so their `x` is computed from the width;
- the export legend places each item at `lx += 30 + tw(label, 13, 400) + 22` (e.g. `cx="148.04905700683594"`);
- the row-collision test decides whether a label is drawn at all and in which row.

A size/weight pair not in the table must not silently fall back to another font: raise (or re-measure with
`chrome-metrics.py`, adding the pair to `COMBOS`). Overpass is SIL OFL 1.1; shipping metrics derived from it is fine.

### 3.2 JS string semantics the port must keep

- Slicing is by UTF-16 code unit, so an emoji can be cut in half (a lone high surrogate before the `…`). The JS
  string then holds a lone surrogate; when it is saved through a `Blob` it becomes U+FFFD. Python: work on UTF-16
  units (`to_js`/`from_js` in `quickscore_ref.py`) and write files with lone surrogates replaced by U+FFFD.
- `trimEnd()` removes the JS whitespace set (`quickscore_ref.js_trim_end`), not Python's `str.rstrip()` set.
- `String(s || '')`: `null`, `undefined`, `''`, `0` all become `''`.

---

## 4. `mapSVG(exp, availW)` (1898-2043)

Returns `{svg, W, H, heads, geo: {L, plotW}, hidden, thr}`. `exp = true` is the export (Python); `exp = false` the
live map (page). Reads globals `P`, `SC`, `ui.zoom`, `ui.fic`, `ui.sel`. Output is one string built by
concatenating element strings in a fixed order (4.4). Python signature used by `map_ref.py`:
`map_svg(P, SC, tw, exp, avail_w, zoom, fic=None, sel=None)`.

### 4.1 Number formatting (critical)

Every number is interpolated with JS `Number#toString`: integers print without `.0` (`178`, not `178.0`), other
values print the shortest round-trip digits (`920.4399999999999`, `769.8000000000001`, `157.85`, `0.45`), and
exponent form only below 1e-6 or from 1e21. Python's `repr` gives the same digits but `178.0`/`5e-05` style output,
so all numbers go through `js_num` (`map_ref.py`). Keep the arithmetic in the same order as the JS (float rounding
shows in the output: `x0 + clamp(p,0,100) / 100 * (x1 - x0)`, `yC + fs * .35`, `150 * 1.35 = 202.50000000000003`).
`Math.round` is half-up (`quickscore_ref.js_round`), not Python's banker's rounding.

### 4.2 Constants and derived geometry

| Name | Value | Notes |
|---|---|---|
| `z`, `thr` | `ui.zoom`, `thrOf(z)` | `thrOf(z) = z < 1 ? 3 : z < 2 ? 2 : 1` |
| tiers | `tierOf(e)`: major 3, detail 1, anything else 2 | a beat shows when `tier >= thr` |
| `LVL` | `{3: 'Major beats only', 2: 'Major and minor beats', 1: 'Every beat, down to small details'}` | |
| `rad(e)` | major 13, detail 8, else 10.5 | station radius |
| `narrow` | `!exp && availW < 560` | export is never narrow |
| `L`, `R` | `narrow ? 104 : 178`, `26` | lane-name column and right margin |
| `need(evs)` | `evs.reduce((a, e) => a + 2*rad(e) + 5, 0) * 1.12` | width that fits all shown stations |
| `fitW` | `exp ? 1280 : availW` | |
| `plotW` | `Math.round(Math.max((fitW - L - R) * Math.max(1, z), need(cShownEv), ...lanes.map(f => need(fShownEv(f))), 300))` | |
| `W` | `L + R + plotW` | export at z <= 1 with few beats: 1280 |
| `x0`, `x1` | `L`, `W - R` | |
| `X(p)` | `x0 + clamp(p, 0, 100) / 100 * (x1 - x0)` | |
| `rowsN` | `z >= 2 ? 3 : 2` | canon label rows |
| `ficLabels` | `z >= 1.5` | every shown fic beat gets a label |
| `TOP` | `exp ? 70 : 0` | room for title and finding in the export |
| `yC` | `TOP + (rowsN === 3 ? 108 : 84)` | canon line y |
| `LH` | `ficLabels ? 128 : 104` | lane height |
| `H` | `yC + 36 + lanes.length * LH + (exp ? 64 : 10)` | |
| `lblW` | `(narrow ? 90 : 150) * (z >= 3 ? 1.7 : z >= 1.5 ? 1.35 : 1)` | max label width |
| `font` | `'Overpass, Arial, Helvetica, sans-serif'` | |
| lane `li` | `top = yC + 36 + li*LH`, `yR = top + 14` (canon-reference rail), `yF = top + 68` (fic line) | |
| canon label rows | `rowY = [yC - 26, yC - 50, yC - 74]` | |
| export legend | `ly = H - 26`, first `lx = 24` | |

Export examples (3 lanes): z = 1: W 1280, H 566, yC 154; z = 1.5: W 1818, H 638; z = 2: W 2356, H 662, yC 178;
z = 12: W 13116.

`PAL_EXP` (1881), export colours (`col(k)` = `PAL_EXP[k]` in export, `var(--k)` live):
`bg #ffffff`, `ink #121418`, `mut #5a606a`, `line #e4e6ea`, `rail #b9bec6`, `same #1f6fd1`, `alt #e89a00`,
`inv #d42a5b`, `om #9aa0a8`, `fl #9097a1`, `onsame #ffffff`, `oninv #ffffff`, `onalt #121418`. These equal the
light-theme CSS variables (lines 19-23). The export legend also uses the literal `#fff`.

`halo` (text outline): export ` stroke="#ffffff" stroke-width="4" paint-order="stroke" stroke-linejoin="round"`;
live ` style="paint-order:stroke;stroke:var(--bg);stroke-width:4px;stroke-linejoin:round"`.

### 4.3 Semantic zoom: which beats are drawn

- Canon: `cShownEv = oa.events.filter(e => tierOf(e) >= thr)` (array order); `cShown` = their ids.
- Fic beat `e` of fic `f` is shown (`ficShown`, 1893-1897) when `tierOf(e) >= thr`, or when `f.al` exists, is not
  stale, and `al.beats[e.id]` has `o`, `rel !== 'new'` and `o` in `cShown` (a beat matched to a shown canon beat shows
  even if it is smaller).
- Beats not shown are drawn as small "ticks" (still clickable in the live map) and counted in `hidden`. Canon ticks:
  every canon beat not in `cShown`. Fic ticks: every event of an analysed lane not shown. A lane without `an` adds
  nothing to `hidden`.

### 4.4 `spread(items, a, b, gap)` (1887-1891)

Sorts `items` **in place** by `x` (stable), then a forward pass `x = max(x, a + r, prev.x + prev.r + r + gap)` and a
backward pass `x = min(x, b - r, next.x - next.r - r - gap)`. Called with `gap = 5` for canon (`a = x0, b = x1`) and
for each fic lane. The sorted array order is the order stations are emitted in. Hidden canon beats keep `X(pos)`
(not spread).

### 4.5 Output, element by element, in order

Every attribute below is exact; `{}` marks interpolation (numbers via `js_num`, text via `esc`, which maps
`& < > " '` to `&amp; &lt; &gt; &quot; &#39;`). Each line is one element string; there is no whitespace between
elements. `map_ref.py` is the verified rendering of this list.

1. Root: `<svg ` + (export: `xmlns="http://www.w3.org/2000/svg" `, live: `id="map" `) +
   `width="{W}" height="{H}" viewBox="0 0 {W} {H}" font-family="{font}" role="img" aria-label="Beat map comparing {esc(o ? o.title : 'the original')} with {n} fanfic{n === 1 ? '' : 's'}. {LVL[thr]}.">`
   (`n` = number of drawn lanes).
2. Export only: `<rect width="{W}" height="{H}" fill="#ffffff"/>` then
   `<text x="24" y="38" font-size="24" font-weight="800" fill="#121418">{esc(P.name)}</text><text x="24" y="60" font-size="14" fill="#5a606a">{esc(trunc(finding(), 170))}</text>`
   (one string; `finding()` counts all fics, hidden or not).
3. Canon head: `<g class="lanehead">` + `<text x="16" y="{yC-6}" font-size="13" fill="{mut}">Original</text><text x="16" y="{yC+13}" font-size="15" font-weight="800" fill="{ink}">{esc(fitText(o ? o.title : '', L - 26, 15, 800))}</text>` + `</g>`.
   The inner part is also pushed to `heads`.
4. Canon line: `<line x1="{x0-12}" y1="{yC}" x2="{x1+12}" y2="{yC}" stroke="{ink}" stroke-width="6" stroke-linecap="round"/>`.
5. If the original has an analysis (`oa`):
   1. `cItems = cShownEv.map(e => ({e, i: num[e.id]-1, x: X(e.pos), r: rad(e)}))`, `spread(cItems, x0, x1, 5)`;
      `cx[id]` = spread x for shown beats, `X(pos)` for hidden ones (`hidden++` each).
   2. Labels: iterate `cItems` sorted by tier descending then `x` ascending (stable). For each:
      `size = tier === 1 ? 12 : 13`, `wt = tier === 3 ? 600 : 400`,
      `txt = fitText(title, tier === 1 ? lblW * .85 : lblW, size, wt)`; skip if `''`;
      `w = tw(txt, size, wt) + 10`, `c = clamp(it.x, w/2 + 2, W - w/2 - 2)` (`clamp` = `max(lo, min(hi, v))`, so `lo`
      wins if `lo > hi`); row = first of `rowsN` rows where every placed interval `[a, b]` has `c + w/2 < a` or
      `c - w/2 > b`; skip if none; record `[c - w/2, c + w/2]`.
      `dim = dimOK && sel.t === 'c' && sel.id !== e.id` (live only); opacity `0.45` if dim else `1`.
      Rows above the first get a leader:
      `<line x1="{it.x}" y1="{rowY[ri]+5}" x2="{it.x}" y2="{yC - it.r - 18}" stroke="{rail}" stroke-width="1" opacity="{op}"/>`.
      Text: `<text x="{c}" y="{rowY[ri]}" text-anchor="middle" font-size="{size}" font-weight="{wt}" fill="{tier === 3 ? ink : mut}" opacity="{op}"{halo}>{esc(txt)}</text>`.
      Emit all leaders first, then all texts.
   3. Ticks, in `oa.events` order, for each canon beat not shown:
      `<g class="st tick" data-k="c|{esc(id)}" tabindex="-1" role="button" aria-label="Canon beat {num[id]}: {esc(title)} (zoom in to show)"><circle cx="{cx}" cy="{yC}" r="7" fill="transparent"/><circle cx="{cx}" cy="{yC}" r="2.3" fill="{bg}"/></g>`.
   4. Stations, in `cItems` (x) order:
      `<g class="st" data-k="c|{esc(id)}" tabindex="{exp ? -1 : 0}" role="button" aria-label="Canon beat {i+1}: {esc(title)}" opacity="{dim ? 0.55 : 1}"><circle class="ring" cx="{x}" cy="{yC}" r="{r+5}" fill="none" stroke="{on || rel ? ink : 'transparent'}" stroke-width="2"/><circle cx="{x}" cy="{yC}" r="{r+6}" fill="transparent"/><circle cx="{x}" cy="{yC}" r="{r}" fill="{bg}" stroke="{ink}" stroke-width="{major 3.5 | detail 2.5 | else 3}"/><text x="{x}" y="{yC + fs*.35}" text-anchor="middle" font-size="{fs}" font-weight="800" fill="{ink}">{i+1}</text></g>`
      with `fs = detail ? 11 : 13`. Live only: `on` = this beat is selected; `rel` = a fic beat is selected and
      `P.stories[sel.fid].al.beats[sel.id].o` is this beat (does **not** check `al.stale`); `dim = dimOK && !on && !rel`.
6. Each drawn lane `f` (`visFics()` order), index `li`:
   1. `<line x1="0" y1="{top-4}" x2="{W}" y2="{top-4}" stroke="{line}" stroke-width="1"/>`
   2. `usable = f.an && f.al && !f.al.stale && SC[f.id]`; `sub` = `'Not analysed yet'` (no `an`) /
      `'Needs comparing again'` (not usable) / `'{pct(overall)} similar'`. `bold = ui.fic === f.id` (**also in the
      export**). `headTxt = <text x="16" y="{yF-6}" font-size="15" font-weight="{bold ? 800 : 600}" fill="{ink}">{esc(fitText(f.title, L - 26, 15, bold ? 800 : 600))}</text><text x="16" y="{yF+14}" font-size="13" fill="{mut}">{esc(sub)}</text>`.
      Emit `<g class="lanehead" data-lane="{esc(f.id)}"><rect x="0" y="{top}" width="{L-8}" height="{LH-8}" fill="transparent"/>{headTxt}</g>`.
      `heads` gets `<line x1="0" y1="{top-4}" x2="{L}" y2="{top-4}" stroke="{line}" stroke-width="1"/><g class="lanehead" data-lane="{esc(f.id)}" style="cursor:pointer"><rect .../>{headTxt}</g>`.
   3. Rail: `<line x1="{x0-12}" y1="{yR}" x2="{x1+12}" y2="{yR}" stroke="{rail}" stroke-width="2" stroke-linecap="round"/>`.
   4. `shown` = ids of shown fic beats (empty without `an`); `linked` = canon ids matched (`o`, `rel !== 'new'`) by
      shown beats, only when usable. Rail dots, in `oa.events` order, for canon beats in `cShown` or `linked`, at
      `x = cx[id]`, `small = id not in cShown`, `st = usable ? (SC.status[id] || 'omitted') : null`,
      `hi` = live selection is this canon beat:
      - `st` null: `<circle cx="{x}" cy="{yR}" r="3.5" fill="{rail}"/>`
      - `omitted`: `<circle cx="{x}" cy="{yR}" r="{hi ? 7 : small ? 3.5 : 5}" fill="{bg}" stroke="{om}" stroke-width="2" stroke-dasharray="3 2.2"/>`
      - else: `<circle cx="{x}" cy="{yR}" r="{hi ? 6.5 : small ? 3 : 4.5}" fill="{col(REL[st].c)}"/>`
   5. Fic line: `<line x1="{x0-12}" y1="{yF}" x2="{x1+12}" y2="{yF}" stroke="{fl}" stroke-width="5" stroke-linecap="round"/>`.
   6. No `an`: `<text x="{(x0+x1)/2}" y="{yF+30}" text-anchor="middle" font-size="13" fill="{mut}">Analyse this fanfic in Sources to place its beats</text>` and the lane ends here.
   7. Ticks, in `fa.events` order, for events not shown (`hidden++`):
      `<g class="st tick" data-k="f|{esc(f.id)}|{esc(e.id)}" tabindex="-1" role="button" aria-label="{esc(f.title)} beat: {esc(e.title)} (zoom in to show)"><circle cx="{X(pos)}" cy="{yF}" r="7" fill="transparent"/><circle cx="{X(pos)}" cy="{yF}" r="2" fill="{bg}"/></g>`.
   8. `items` = shown events `{e, x: X(pos), r: rad(e)}`, `spread(items, x0, x1, 5)`. For each item in that order:
      - `b = usable ? al.beats[e.id] : null`; `rel = !usable ? 'unk' : (b && b.o && b.rel !== 'new' && cx[b.o] != null ? b.rel : 'new')`
        (a match to a canon id that does not exist renders as new).
      - live only: `on` = this fic beat selected; `lk` = a canon beat is selected, `b.o === sel.id` and `rel !== 'new'`;
        `dim = dimOK && !on && !lk`; `op = dim ? 0.3 : 1`.
      - connector for same/altered/inverted: `ox = cx[b.o]`, `y1 = yF - r - 1`, `y2 = yR + (b.o in cShown ? 5 : 3)`,
        `my = (y1 + y2)/2`; `<path d="M{x} {y1} C{x} {my} {ox} {my} {ox} {y2}" fill="none" stroke="{col(REL[rel].c)}" stroke-width="{on || lk ? 3.5 : 2.5}" stroke-linecap="round"{dash} opacity="{dim ? 0.18 : 0.95}"/>`,
        `dash` = altered ` stroke-dasharray="6 4"`, inverted ` stroke-dasharray="1.5 4.5"`, same none.
      - `n` = `canonNum(b.o)` for matched beats, `''` for new/unk.
      - ring: `<circle class="ring" cx="{x}" cy="{yF}" r="{r+5}" fill="none" stroke="{on || lk ? ink : 'transparent'}" stroke-width="2"/><circle cx="{x}" cy="{yF}" r="{r+6}" fill="transparent"/>`.
      - shape: new: `d = r + 2`, `<path d="M{x} {yF-d} L{x+d} {yF} L{x} {yF+d} L{x-d} {yF} Z" fill="{ink}" stroke="{bg}" stroke-width="2"/><text x="{x}" y="{yF + (detail ? 4 : 5)}" text-anchor="middle" font-size="{detail ? 12 : 15}" font-weight="800" fill="{bg}">+</text>`;
        unk: `<circle cx="{x}" cy="{yF}" r="{r}" fill="{om}" stroke="{bg}" stroke-width="2"/>`;
        matched: `<circle cx="{x}" cy="{yF}" r="{r}" fill="{col(c)}" stroke="{bg}" stroke-width="2"/><text x="{x}" y="{yF + fs*.35}" text-anchor="middle" font-size="{fs}" font-weight="800" fill="{col(onsame|onalt|oninv)}">{n}</text>` with `c = REL[rel].c`, `fs = detail ? 10 : 13`.
      - station: `<g class="st" data-k="f|{esc(f.id)}|{esc(e.id)}" tabindex="{exp ? -1 : 0}" role="button" aria-label="{esc(aria)}" opacity="{op}">{ring}{shape}</g>`,
        `aria = '{f.title} beat: {e.title}. ' + (new ? 'New in fic' : unk ? '' : REL[rel].verb + ' canon beat ' + n)`
        (escaped once as a whole; unk leaves a trailing space).
      - label candidates: every item when `ficLabels`, otherwise only `rel === 'new' && weight === 'major' && !narrow`.
   9. Labels: candidates sorted new first, then tier descending, then `x` (stable). `size = ficLabels ? 12 : 13`,
      `wt = tier === 3 || new ? 600 : 400`, `txt = fitText(title, ficLabels ? lblW * .9 : 140, size, wt)` (skip `''`),
      `w = tw(txt) + 10`, `c = clamp(it.x, x0 + w/2 - 20, W - w/2 - 2)`; rows: 2 when `ficLabels`, else 1, same
      collision rule; `y = ficLabels ? yF + 31 + ri*16 : yF + r + 17`;
      `<text x="{c}" y="{y}" text-anchor="middle" font-size="{size}" font-weight="{wt}" fill="{new || tier === 3 ? ink : mut}" opacity="{op}"{halo}>{esc(txt)}</text>`.
   10. Emit all connectors, then all stations, then all labels of the lane.
7. Export only, legend: for each `[draw, label]` emit `draw(lx)` then `<text x="{lx+30}" y="{ly+5}" font-size="13" fill="#5a606a">{label}</text>` and set `lx = lx + 30 + tw(label, 13, 400) + 22`:
   - `<circle cx="{x+10}" cy="{ly}" r="8" fill="#1f6fd1"/>` `Same beat`
   - `<circle cx="{x+10}" cy="{ly}" r="8" fill="#e89a00"/>` `Altered (dashed link)`
   - `<circle cx="{x+10}" cy="{ly}" r="8" fill="#d42a5b"/>` `Inverted (dotted link)`
   - `<path d="M{x+10} {ly-9} L{x+19} {ly} L{x+10} {ly+9} L{x+1} {ly} Z" fill="#121418"/>` `New in fic`
   - `<circle cx="{x+10}" cy="{ly}" r="6" fill="#fff" stroke="#9aa0a8" stroke-width="2" stroke-dasharray="3 2.2"/>` `Dropped canon beat`
   - `<circle cx="{x+10}" cy="{ly}" r="8" fill="#fff" stroke="#121418" stroke-width="3"/>` `Numbers = canon beat`

   then `<text x="{W-24}" y="{ly+5}" text-anchor="end" font-size="13" fill="#5a606a">{LVL[thr]}{hidden ? ' ({hidden} smaller beats not shown)' : ''}</text>`.
8. `</svg>`.
9. Live only, `heads` strip: `hw = L - 6`;
   `<svg width="{hw}" height="{H}" viewBox="0 0 {hw} {H}" font-family="{font}" aria-hidden="true"><rect width="{hw}" height="{H}" fill="var(--bg)"/><line x1="{hw-.5}" y1="0" x2="{hw-.5}" y2="{H}" stroke="var(--line)"/>{heads}</svg>`
   (`''` in export). `geo = {L, plotW: x1 - x0}`.

### 4.6 What differs in the live map (page only)

`id="map"`, no `xmlns`, no background/title/finding/legend, `TOP = 0`, bottom pad 10, colours as CSS variables (so
dark mode works), `tabindex="0"` on stations, halo as a `style`, narrow layout under 560 px (`L = 104`, labels 90 px
base, no new-major labels below zoom 1.5), plot fits `availW`, selection ring and dimming:
`dimOK = sel && !sel.auto && selTier(sel) >= thr` (dim only while the selected beat itself is drawn).

---

## 5. The export in Python

### 5.1 Entry point
`exportSvg()` (3111) = `mapSVG(true, 1280)` after scores are current. Python:
`export_svg(project, zoom, fic) -> {svg, W, H, hidden, thr}` (see `map_ref.export_svg`). Used by SVG export, PNG
export (rasterise the same SVG at `W x H`) and the HTML report (embeds `svg` in a `<figure>`; its CSS uses
`max-width: none` when `W > 1280`). Those three are the exports spec's; only the SVG string is specified here.

### 5.2 Inputs that come from the page today
The export is not a pure function of the project. It depends on:
- `ui.zoom` (which beats show, `W`, label rows, legend text). Python API takes `zoom` (clamp to `[0.5, 12]`; the page
  stores values rounded to 3 decimals). Default when absent: 1.
- `ui.fic` (that lane's title is weight 800 and fitted at 800). Python API takes `fic`. Default when absent: the first
  id in `ficIds` that exists (what `render()` sets). A hidden or unknown id bolds nothing.
- `P.hidden` (lanes not drawn) and all stories/scores: project data, already in Python.
- Not used: `ui.sel` (export never shows selection), the window width.

### 5.3 Preconditions and errors
`doExport` (3192) refuses every map-based export when the original is missing or not analysed ("Analyse the original
first."). `mapSVG` itself copes with no original/no analysis (it draws the header and lanes only), but Python should
keep the refusal. A project with no fanfics exports fine (header, canon lane, legend).

### 5.4 Character encoding
Write UTF-8. Replace lone surrogates (possible after `fitText` cuts an emoji) with U+FFFD, as a browser `Blob` does.

### 5.5 Fonts in the exported file
The SVG names `Overpass, Arial, Helvetica, sans-serif` but does not embed or link a font; labels were fitted to
Overpass widths. Viewers without Overpass fall back (slight overflow is possible today too). The PNG today is drawn
from the SVG through an `<img>`, which cannot use the page's web fonts, so it renders with whatever matching font
the system has (open question 4).

### 5.6 Behaviour to verify in Python tests
Run `test_map_ref.py` against the production module (swap the import): replay widths must be byte-identical for all
19 scenarios (export and live), fake widths byte-identical, table widths identical for the Latin scenarios. Add fuzz
tests by generating random projects in node (`load.mjs` + `fakeMeasure`) and comparing.

---

## 6. Page-side display code (stays JavaScript)

### 6.1 `render()` (1812-1820)
`computeAll()` (becomes: use scores from Python); drop `ui.fic` if its story is gone; default `ui.fic` to the first
fic; if `validSel(ui.sel)` fails, `ui.sel = pickDefault()`; then `renderHero`, `renderLegend`, `renderLaneChips`,
`drawMap`, `renderDetail`, `renderTab`; `#bUndo.disabled = !ui.undo.length` (becomes Python's can-undo flag); status:
sample project shows `'sample'`, leaving the sample switches back to `'memory'`/`'saved'`.

### 6.2 `renderProjSel()` (1821-1828)
Options `<option value="{esc(id)}"{selected}>{esc(trunc(name, 60))}</option>` from `projList`; if the open project is
not the example and not in the list, it is prepended; plus `<option value="example">Example: Romeo and Juliet</option>`
first when the example is open, last otherwise. Change opens that project (`openProject`, 3285).

### 6.3 `finding()` (1829-1840) - text Python must produce identically
- no original: `Add the original story to start.`
- original not analysed: `Analyse “{title}” to map its beats, then add fanfics to compare against it.`
- no fic has scores: `The original maps to {N} beats ({M} major). ` + (`Analyse the fanfics to see how they line up.` if
  there are fics, else `Add a fanfic to compare.`)
- one scored fic: `“{title}” is {pct} similar: it keeps or reworks {kept} of {total} canon beats` + (if `div`:
  ` and first departs at beat {canonNum(div.id)}, “{div.title}”`) + `.`
- several: sort by `overall` descending (stable); `“{best}” tracks the original most closely ({pct}, {counts.same} beats unchanged); “{worst}” departs furthest ({pct}, {inverted + omitted} beats inverted or dropped).`

Curly quotes are U+201C/U+201D. Counts all fics, including hidden lanes. Not escaped here (the callers escape).

### 6.4 Hero (1841-1861)
- `pname` textarea gets `P.name` unless it has focus; `fitName()` sets its height to `scrollHeight`.
- `#finding` = finding text; `#sampleNote` visible only for the example.
- One tile per fic (all fics, hidden too): `<button class="tile" type="button" data-tile="{id}"><div class="tn">{title}</div>{body}</button>`.
  With scores: `<div class="big">{pct}<small>similar</small></div>` + `segBar(s)` +
  `<div class="cap">{same} same · {altered} altered · {inverted} inverted · {omitted} dropped · {new} new{ · job}</div>`.
  Without: `<div class="cap">{job || (an ? 'Needs comparing with the original' : 'Not analysed yet')}</div>`.
  Job text (not for the example) from the story's unfinished job: running analyse `Analysing…`, running compare
  `Comparing…`, waiting `Waiting to retry`, queued `Queued`.
- No fics: `<button class="tile empty" type="button" data-act="addfic">Add a fanfic to compare</button>`.
- `#tiles.one` when there are at most 4 tiles.
- `segBar(s, cls = 'stack')`: `<div class="{cls}" aria-hidden="true">` + for `[same,same],[altered,alt],[inverted,inv],[omitted,om]`
  with a non-zero count `<i style="flex:{count};background:var(--{c})"></i>` + `</div>`.
- `scheduleJobsUi` (2677) re-renders the hero (and the empty map) when jobs change, so job captions are live.

### 6.5 Legend and lane chips (1862-1878)
- `#legend`: eight `<span>{icon}{label}</span>`: Same beat, Altered, Inverted, New in fic, Dropped from canon, Major,
  Minor, Small detail; icons from `legendSvg` (inline SVGs in CSS colours: line + dot with dash `5 3` altered,
  `1.5 3` inverted; ink diamond; dashed circle; three ring sizes).
- `#laneChips` (only with 2+ fics): `<button class="chip" type="button" data-lane-toggle="{id}" aria-pressed="{!hidden}"><b></b>{trunc(title, 34)}</button>`.
  Click toggles the id in `P.hidden` through `mutate(..., {undo: false})` (3210): a saved project edit, not undoable.

### 6.6 `drawMap()` (2045-2063)
- Original missing or not analysed: `ui.mapGeo = null`, remove `pan`, render `.empty-map` with
  `This project has no original yet.` or `“{title}” has not been analysed yet. Map its beats to draw the timeline.`
  plus either the job line (`<p class="jline" data-jl="{id}">{storyJobText}</p>` and a "Show the queue" button,
  `data-act="jobs"`) when an unfinished job exists for it (not for the example), or the buttons
  `Analyse with {engDesc(defEng, defModel)}` (`data-act="analyse" data-sid data-eng data-model`), `Options…`
  (`data-act="runopts" data-kind="analyse"`) and, unless the default engine is quick, `Quick analyse`
  (`data-eng="quick"`); then `updZoomUi(null)`.
- Otherwise: `w = wrap.clientWidth || 900`; keep `scrollLeft`; `m = mapSVG(false, w - 2)`; remember the focused
  `data-k`; `wrap.innerHTML = <div class="mapin" style="width:{W}px"><div class="mapheads" id="mapHeads">{heads}</div>{svg}</div>`;
  restore scroll and focus; `ui.mapGeo = m.geo`; `scrollPaddingLeft = L + 8 px`; class `pan` when `W > w + 2`;
  `updHeads()`; `updZoomUi(m)`.
- `updHeads()`: `#mapHeads.on` when `scrollLeft > 4` (the pinned lane-name strip fades in once the map scrolls).

### 6.7 Zoom (793, 2065-2087, 3241-3250, 3304-3307, 3336-3346)
- `ZMIN 0.5`, `ZMAX 12`, `ZSTOPS [0.5, 1, 1.5, 2, 3, 4, 6, 8, 12]`; zoom saved in `localStorage['cbm:zoom']` (per
  browser, all projects).
- `updZoomUi(m)`: range value `log2(z)` (range input -1..3.585, step .01), controls disabled without a map, `−` at
  ZMIN, `+` at ZMAX, Fit at 1 (1e-6 tolerance); `aria-valuetext "{round(z*100)}%, {LVL}"`; `#zLvl`
  `"{round(z*100)}% · {LVL[m.thr]}{ · N smaller hidden}"`.
- `zoomTo(z, clientX)`: round to 3 decimals and clamp; ignore if no map or change < 1e-4; keep the story position under
  the pointer (or view centre): `frac = (scrollLeft + vx - L) / plotW` before, `scrollLeft = L + frac*plotW - vx`
  after; an auto selection is re-picked for the new zoom (`pickDefault`, `renderDetail`).
- `zoomStep(dir)`: next stop above `z + 1e-3` / below `z - 1e-3`.
- Input: buttons, range (`2^value`), Ctrl/⌘+wheel (`deltaMode` line ×16, page ×400, `factor = exp(-clamp(dy, -200, 200) * .0025)`,
  accumulated per animation frame by `zoomBy`), two-finger pinch, keys `+`/`=`, `-`/`_` (around the focused beat),
  `0` (zoom 1 and scroll to start); keys ignored while typing, in a dialog, with modifiers, or in the jobs panel.

### 6.8 Selection (2089-2125) and clicks (3204-3239)
- `pickDefault()`: the canon beat with the highest `n + (major 1.5 | detail -0.5 | 0) + (shown at this zoom ? 100 : 0)`,
  `n` = visible lanes whose score status for it is not `same` (first wins ties); returns `{t:'c', id, auto:true}`.
- `validSel(s)`: the beat still exists in its story's analysis.
- `selTier(sel)`: a canon beat's tier; a fic beat's tier raised to its matched canon beat's tier (unless stale).
- `revealSel()`: for a user selection, raise the zoom if the beat is hidden (tier 2: `max(1, min(z, 1.99))`, tier 1:
  2), redraw, and scroll it to the centre if it is out of view (smooth unless reduced motion).
- Click `[data-k]` `c|id` / `f|fid|id`: select (a fic beat also sets `ui.fic`), hide tooltip, `drawMap`,
  `renderDetail`, `revealSel`. Enter/Space on a focused station clicks it and keeps focus. Click lane head
  `[data-lane]`: `ui.fic` and full render. Click tile: `ui.fic`, tab Scores, full render, scroll to tabs.
- Drag to pan (mouse, >5 px, pointer capture; the click after a drag is swallowed). Tooltip on hover (not touch):
  `tipFor(k)` positioned 14/16 px from the pointer, flipped at the window edges.
- Redraw on width change > 4 px (`ResizeObserver`) and when web fonts finish loading (`document.fonts.ready`, so live
  labels are re-fitted with Overpass).
- Project name field: change (trimmed, non-empty, different) saves a rename through `mutate` (undoable); Enter blurs.

---

## 7. Behaviour the dropped browser machinery gave this area, and the Python equivalent

- Several tabs on one project: each tab has its own zoom, selection, current fic and scroll; name and lane
  visibility (`hidden`) are project data shared by all tabs. Python keeps the project; the page must get a push (SSE or
  similar) when the project changes elsewhere (another tab, a finished job) and call `render()`, which keeps its own UI
  state and repairs a selection or current fic that disappeared (`validSel`, `ui.fic` fallback). Today's merge
  (`rebaseLive` 926-929) also clears the selection when another tab changed the story it belongs to, and clears
  `ui.fic` when that story was removed; the page should do the same on a change notification that names the touched
  stories.
- Hidden-lane toggles from two tabs: `hidden` is merged as one field (`PKEYS`, 881; `rebaseLive` 911 keeps this tab's
  value when both tabs changed it), so two near-simultaneous toggles of different fics can lose one. With Python as the
  single writer, make the toggle an atomic add/remove of one id so both survive.
- Job captions on tiles and the empty map update live (`scheduleJobsUi`); with jobs in Python the page needs job
  events.

---

## 8. Page needs (data and calls the display code in this area needs from Python)

1. Project view: `id`, `name`, `sample`, `originalId`, `ficIds`, `hidden`, and per story `id`, `title`, `role`,
   `an` (events with `id, pos, weight, fn, title, summary, outcome, chars, drivers`; `chars` for names), `al`
   (`beats {o, rel, sim, note}`, `omitted`, `stale`, `verdict`, characters/themes for the tabs). Text bodies are not
   needed by the map.
2. Scores per fic as Python computes them (`overall`, `counts`, `status`, `best`, `kept`, `total`, `order`, `motives`,
   `chars`, `div` as `{id, title}`, `divRel`), `null` when not comparable. The map, tiles, `pickDefault`, the detail
   strip and the tabs all read them.
3. The `finding` sentence (Python's, identical to section 6.3).
4. Live job state per story: unfinished job `{status, kind, step, error, eng, model}` and the last failed one, pushed
   as it changes (tiles, empty-map job line, "Show the queue").
5. Engine defaults: default engine, default model and its display text (`engDesc`) for "Analyse with …", and whether
   the default is quick.
6. Project list `[{id, name}]` for the project menu; can-undo flag; store status.
7. A change notification (with a revision) whenever the open project changes, so the page re-renders.
8. Calls: rename project; toggle lane visibility (one fic id, not undoable); enqueue analyse `{sid, eng, model}` (empty
   map buttons); export `{kind: svg|png|html, zoom, fic}` returning the file (name `{slug(name)}-beat-map.svg|png`,
   `{slug}-report.html`).

---

## 9. Port risks

1. Text widths: no canvas in Python. Use the Chrome-measured Overpass table with kerning; a plain per-character or
   Arial/Liberation metric changes truncation, label rows, label `x` near the edges and every export legend `x`.
2. Number output: JS `toString` digits (`920.4399999999999`, `157.85`, never `178.0`); half-up `Math.round` for
   `plotW` and `pct`; same arithmetic order as the JS.
3. UTF-16 slicing in `fitText`/`trunc` and the JS `trimEnd` whitespace set; lone surrogates written as U+FFFD.
4. Element order: leaders before canon label texts; canon ticks before canon stations; per lane, connectors then
   stations then labels; stations in post-sort `x` order (from `spread`), labels in their own priority order.
5. Sort keys and stability: canon labels `(tier desc, x)`; fic labels `(new first, tier desc, x)`; `spread` sorts by
   `x` and mutates the list.
6. The export depends on the page's `zoom` and `fic`; forgetting `fic` changes one lane title's weight and fitting.
7. `hidden` counts canon beats not shown plus fic ticks; lanes without analysis add nothing; the legend text uses it.
8. A fic beat matched to a canon id that no longer exists is drawn as "new" (diamond, no connector), while the rail
   dot logic only iterates real canon events.
9. `finding()` counts hidden fics; lanes only visible ones (`visFics`).
10. Label clamp with `lo > hi` returns `lo` (labels wider than the plot).
11. Canon ring highlight of a selected fic beat ignores `al.stale` (live only).
12. Fic-station `aria-label` is escaped once as a whole; the `unk` case ends with `". "`.
13. Escaping: `&#39;` for `'` (core spec); `LVL`, legend labels and fixed texts are not escaped (constants).
14. Duplicate event ids: `num` (canon station numbers) takes the last index, `canonNum` the first.
15. Large zooms give very wide SVGs (z = 12: W 13116); PNG size limits are the exports spec's concern.

## 10. Open questions

1. Live map: keep `mapSVG` (live branch) in page JS as recommended, or have Python serve live SVG too? Keeping it means
   two copies of the geometry; the parity tests here cover both modes, so either side can be checked.
2. Export API: accept `zoom` and `fic` from the page (exact parity, recommended), or always export at zoom 1 with no
   bold lane (simpler, output changes)?
3. Non-Latin text widths: accept the table's fallbacks (CJK 1 em, emoji 1.2477 em, unknown = U+FFFD width), or bundle
   Overpass plus a HarfBuzz shaper (uharfbuzz) and a fallback font for closer widths?
4. PNG: which font should Python's rasteriser use? Today the browser draws the SVG image with system fonts (web fonts
   are not available inside an SVG image), so matching today means "system sans"; bundling Overpass would look like
   the page but differ from today's PNG.
5. Lane toggles: keep `hidden` as a whole-field write (today's behaviour) or make Python apply single-id toggles so two
   tabs cannot lose each other's change?
