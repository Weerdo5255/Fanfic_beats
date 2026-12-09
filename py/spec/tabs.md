# Spec: rendering of the detail strip and the five tabs (index.html 2110-2271)

Source: `/home/user/fanfic_fix2/index.html` (read-only). Line numbers are 1-based and refer to that file.
Area: `pickDefault`, `validSel` (the detail strip's selection helpers, 2111-2125), `charName`, `driversHtml`, `charsHtml`,
`renderDetail` (2126-2160), `renderTab`, `meter`, `tabScores`, `howHtml`, `tabMatrix`, `traitTags`, `CST`, `statusChip`,
`tabChars`, `themeTags`, `tabAnalysis`, `engineLabel`, `tabSources` (2162-2271).

Summary: everything in this area is display code and **stays in the page's JavaScript**. None of it computes anything the
Python side has to own; it formats data that Python produces (analyses `an`, alignments `al`, scores, verdicts, job state,
engine state). The port job here is to **rewire the data sources** (globals `P`, `SC`, `Q`, `SRV`, `aiState`, localStorage)
to the state the Python server sends, keep the HTML byte-identical except for deliberate fixes (section 9), and keep the
button `data-*` attributes the click handler and `keepFocus` rely on. `CST` is the only "both" (its labels are also used
by the Markdown export, which moves to Python).

A golden harness records today's output for 28 scenarios: `tabs-harness/` next to this file (section 11).

---

## 1. Classification

| Name | Lines | Class | Note |
|---|---|---|---|
| `pickDefault` | 2111-2120 | page | Chooses the auto-selected canon beat. Reads scores (`SC[fid].status`, from Python) and the page's zoom and hidden lanes. |
| `validSel` | 2121-2125 | page | Is a selection still pointing at an existing beat. |
| `charName` | 2126 | page | Character id to name within one analysis. |
| `driversHtml` | 2127 | page | "Why:" line of a beat. |
| `charsHtml` | 2128 | page | Character tags of a beat. |
| `renderDetail` | 2129-2160 | page | The detail strip under the map (`#detail`). |
| `renderTab` | 2163-2167 | page | Tab switcher: sets ARIA, fills `#tabBody`. |
| `meter` | 2168 | page | One labelled bar in the Scores tab. |
| `tabScores` | 2169-2182 | page | Scores tab. |
| `howHtml` | 2183-2191 | page | Static "How the scores are worked out" text. Its numbers must match Python's scoring constants (`RELW`, `WEIGHTW`, the overall weights in `scoreFic` 1797); its engine list needs a wording change (section 9). |
| `tabMatrix` | 2192-2206 | page | Beat matrix tab. |
| `traitTags` | 2207-2209 | page | Trait tag list (kept / lost / added). |
| `CST` | 2210 | both | Character status table `{faithful: ['same','Faithful'], changed: ['alt','Changed'], absent: ['om','Absent'], new: ['ink','New']}`. Page: colour token + chip label. Python: the label (`CST[a.status][1]`) is printed by the Markdown export (`buildMd` 3163), which moves to Python. **Python is the source of truth for the status values and labels**; the page keeps the colour tokens. |
| `statusChip` | 2211 | page | Character status chip. |
| `tabChars` | 2212-2231 | page | Characters tab. Inner helper `side` (2222). |
| `themeTags` | 2232 | page | Theme tag list or "none". |
| `tabAnalysis` | 2233-2248 | page | Analysis tab. |
| `engineLabel` | 2249-2253 | page | "analysed with ..." line for a story. Must keep the `claude` label for stored/imported data even though the claude.ai engine is gone. Not used by any export. |
| `tabSources` | 2254-2271 | page | Sources tab. Inner helpers `card` (2256-2264), `llmOK` (2265), `engNote` (2266-2268), `todo` (2269). Its claude.ai branches (`aiState`, engine `claude`) drop; see 3.15. |

Counts: python 0, page 18, both 1, drop 0 (19 names). Inner helpers are covered with their parent.

Names from other areas that this code reads (their owners' specs define them; listed so the rewiring is complete):

| Name | Lines | What this area uses it for | Port source |
|---|---|---|---|
| `$`, `$$` | 461-462 | `#detail`, `#tabs .tab`, `#tabBody` | page |
| `esc`, `clamp`, `pct`, `trunc`, `wordCount`, `fmtWhen` | 463-470 | formatting | page copies (JS semantics, see core.md 2.3-2.8) |
| `REL`, `relChip` | 478-485 | relation chips, labels | page (labels: Python source of truth) |
| `P` | 789 | the open project | server state (section 6) |
| `aiState` | 791 | claude.ai engine state in `tabSources` | drop; replaced by "config not loaded yet" |
| `ui` | 794 | `ui.sel`, `ui.fic`, `ui.tab`, `ui.zoom` | page |
| `orig`, `fics`, `visFics` | 798-800 | story lists | page, over server state |
| `ENG`, `isSrvEng`, `SRV`, `engState`, `defEng`, `defModel`, `srvDefModel`, `engDesc` | 1180-1221 | engine labels and default engine on buttons | page over server engine state (section 6.5) |
| `WLBL` | 1766 | weight label in detail meta | page |
| `SC` | 1767 | scores | server (`scores`), never computed on the page |
| `canonNum` | 1803 | canon beat number | page (index + 1 in the original's `an.events`) |
| `verdictFor` | 1804-1809 | verdict sentence | server (`verdicts`) |
| `segBar`, `SEGS` | 1841-1842 | stacked bar in Scores tab | page |
| `tierOf`, `thrOf` | 1884-1885 | `pickDefault` zoom tiers | page |
| `Q`, `pendingJob`, `lastFailed` | 2309-2323 | job state per story | server (`jobs` per story, section 6.4) |
| `jobTitle`, `storyJobText` | 2634, 2645-2651 | job line text | page over server job state |
| `keepFocus` | 2668-2672 | focus restore after re-render | page |

---

## 2. Selection model (detail strip)

Selection `ui.sel` is one of:
- `{t: 'c', id: canonEventId, auto?: true}` - a canon beat (`auto` = chosen by `pickDefault`, not by the user);
- `{t: 'f', fid: ficStoryId, id: ficEventId}` - a fanfic beat.

String forms used in the DOM: map keys `c|<id>` / `f|<fid>|<id>` (`data-k`), and `data-goto="f|<fid>|<eid>"` in the
detail list. Ids containing `|` would break them (validate ids, core.md risk 20).

### 2.1 `pickDefault()` (2111-2120) - page
1. `o = orig()`; if `!o || !o.an || !o.an.events.length` return `null`.
2. `thr = thrOf(ui.zoom)` where `thrOf(z) = z < 1 ? 3 : z < 2 ? 2 : 1` and `tierOf(e) = major 3, detail 1, else 2`.
3. For each canon event `e` in `o.an.events` order:
   `n` = number of **visible** fics (`visFics()`: `ficIds` order, minus `P.hidden`) whose score `s = SC[f.id]` is non-null
   **and** `s.status[e.id] !== 'same'` (so altered, inverted and dropped/undefined all count);
   `k = n + (weight === 'major' ? 1.5 : weight === 'detail' ? -0.5 : 0) + (tierOf(e) >= thr ? 100 : 0)`.
4. Keep the first event with the strictly greatest `k` (ties: earliest in `events` order; `bestN` starts at `-Infinity`).
5. Return `{t: 'c', id: best.id, auto: true}`.

Meaning: prefer a beat drawn at the current zoom level, then the beat most fics depart from, with a bonus for major
beats. Recorded in golden `pickDefault` per scenario for zooms 0.5, 1, 1.5, 2, 4 (example: `e7` "Mercutio killed" at zoom 1).
Callers: `render()` 1816 and `renderDetail` 2133 (when the selection is invalid), `zoomTo` 2079 (re-picks only when the
current selection is `auto`). `revealSel` 2098 ignores `auto` selections.

### 2.2 `validSel(s)` (2121-2125) - page
`false` for a falsy `s`. `t === 'c'`: the original exists, has `an`, and an event with `id === s.id`. Otherwise:
`P.stories[s.fid]` exists, has `an`, and an event with `id === s.id`. It does **not** check hidden lanes (a selected beat
in a hidden lane stays selected) or `al` state. Event ids are positional after a re-analysis (`e1..eN`), so a selection
can silently move to a different beat with the same id; the queue clears `ui.sel` when an analysis lands in the open
project (2506), saveBeat sets it to the saved beat (2900), deleteBeat clears it (2910). Keep these resets: when the
server pushes "story re-analysed" for the open project, the page sets `ui.sel = null`.

### 2.3 `charName(an, id)` (2126) - page
`((an.chars || []).find(c => c.id === id) || {}).name || id` - the name, or the raw id when not found (or name empty).

### 2.4 `driversHtml(an, e)` (2127) - page
If `e.drivers` is a non-empty array: `<p><b>Why:</b> ` + `drivers.map(d => esc(charName(an, d.c)) + ' ' + esc(d.why)).join('; ')` + `</p>`; else `''`.

### 2.5 `charsHtml(an, e)` (2128) - page
If `e.chars` non-empty: `<div class="tags" style="margin-top:8px">` + per id `<span class="tag">${esc(charName(an, c))}</span>` + `</div>`; else `''`.

---

## 3. Exact behaviour of each view

Templates below are exact unless marked "abridged"; `{x}` means an interpolated value, `esc` is applied only where shown.
Literal typographic characters: `·` (U+00B7), `“ ”` (U+201C/U+201D), `…` (U+2026), `−` (U+2212 in howHtml).

### 3.1 `renderDetail()` (2129-2160) - page

Target `box = $('#detail')` (markup line 309: `<div class="detail" id="detail" aria-live="polite">`).

1. `o = orig()`; if `!o || !o.an`: `box.hidden = true`, return (the old HTML is left in place but hidden).
2. `box.hidden = false`. If `!validSel(ui.sel)` then `ui.sel = pickDefault()`.
3. `sel = ui.sel`; if null (only when the original has no events): `box.innerHTML = '<p class="note">Select a station on the map to see its details.</p>'`.

**Canon beat** (`sel.t === 'c'`, 2135-2147): `i` = index of the event, `e` = the event.
Rows, one group per **visible** fic (`visFics()`), joined with `''`:
- no score (`SC[f.id]` null): `<li><b>{esc(f.title)}</b> <span class="note">{f.an ? 'needs comparing again' : 'not analysed'}</span></li>`
- `st = s.status[e.id] || 'omitted'`; if `'omitted'`:
  `<li>{relChip('omitted')} <b>{esc(f.title)}</b><div class="note">{esc(f.al.omitted[e.id] || 'No corresponding beat.')}</div></li>`
- otherwise one `<li>` per fic event `fe` (in the fic's `an.events` order) with `f.al.beats[fe.id].o === e.id` - **all**
  matches, not only the best one (a canon beat split over several fic beats lists each, each with its own relation; golden
  `split-beat`), and regardless of `rel`:
  `<li><button type="button" data-goto="f|{esc(f.id)}|{esc(fe.id)}">{relChip(b.rel)} <b>{esc(f.title)}</b> · {Math.round(fe.pos)}%: {esc(fe.title)}<div class="note">{esc(b.note || fe.summary)}</div></button></li>`

HTML (source lines 2145, 2146, 2147; the second and third start with a newline and 4 spaces):
```
<div class="dhead"><span class="dnum">{i + 1}</span><div class="dtit"><h3>{esc(e.title)}</h3><p class="meta">Original · {WLBL[e.weight] || e.weight} · {esc(e.fn)} · {Math.round(e.pos)}% through</p></div><div class="dact"><button class="btn sm" type="button" data-act="editbeat" data-sid="{esc(o.id)}" data-eid="{esc(e.id)}">Edit beat</button><button class="btn sm" type="button" data-act="addbeat" data-sid="{esc(o.id)}" data-pos="{e.pos}">Add beat</button></div></div>
    <div class="dgrid"><div><h4>What happens</h4><p>{esc(e.summary)}</p>{e.outcome ? '<p><b>Result:</b> ' + esc(e.outcome) + '</p>' : ''}{driversHtml(o.an, e)}{charsHtml(o.an, e)}</div>
    <div><h4>In the fanfics</h4>{rows ? '<ul class="flist">' + rows + '</ul>' : '<p class="note">Add a fanfic to see how it treats this beat.</p>'}</div></div>
```
(`WLBL = {major: 'major beat', minor: 'minor beat', detail: 'small detail'}`; the fallback `e.weight` is not escaped, section 9.)
`rows` is empty when there are no visible fics (all hidden, or none): golden `hidden-all`, `no-fics`.

**Fanfic beat** (`sel.t === 'f'`, 2148-2159): `f = P.stories[sel.fid]`, `e` = its event.
- `b = (f.al && !f.al.stale) ? f.al.beats[e.id] : null` (`undefined` if the beat has no entry).
- `oe = (b && b.o) ? canon event with id b.o : null` (null when `b.o` is dangling).
- `rel = oe ? b.rel : b ? 'new' : null`.
- Right column (`right`):
  - `!b`: `<p class="note">This fanfic needs comparing with the original before its beats can be matched.</p>`
  - `oe`: `<p>{relChip(rel)} canon beat {canonNum(oe.id)}: <b>{esc(oe.title)}</b></p><p class="note">{esc(b.note)}</p><p style="margin-top:8px">{esc(oe.summary)}</p>{driversHtml(o.an, oe)}` (the canon beat's drivers, named from the **original's** characters; `b.note` may be empty, giving an empty `<p class="note"></p>`)
  - else: `<p>{relChip('new')}</p><p class="note">{esc(b.note || 'No canon counterpart.')}</p>` (also for a dangling `b.o`: golden `dangling-canon-ref`)
- Number disc colour: `fillC = (rel && rel !== 'new') ? REL[rel].c : 'ink'` (so `same`, `alt`, `inv` or `ink`); text colour
  token `alt -> onalt`, `ink -> bg`, otherwise `onsame` (also for `inv`; `--oninv` exists but is not used here).

HTML:
```
<div class="dhead"><span class="dnum f" style="background:var(--{fillC});color:var(--{textC})">{oe ? canonNum(oe.id) : '+'}</span><div class="dtit"><h3>{esc(e.title)}</h3><p class="meta">{esc(f.title)} · {WLBL[e.weight] || e.weight} · {esc(e.fn)} · {Math.round(e.pos)}% through{oe ? ' (canon: ' + Math.round(oe.pos) + '%)' : ''}</p></div><div class="dact"><button class="btn sm" type="button" data-act="editbeat" data-sid="{esc(f.id)}" data-eid="{esc(e.id)}">Edit or rematch</button><button class="btn sm" type="button" data-act="addbeat" data-sid="{esc(f.id)}" data-pos="{e.pos}">Add beat</button></div></div>
    <div class="dgrid"><div><h4>In “{esc(f.title)}”</h4><p>{esc(e.summary)}</p>{Result line as above}{driversHtml(f.an, e)}{charsHtml(f.an, e)}</div><div><h4>Against the original</h4>{right}</div></div>
```
"Add beat" passes the clicked beat's raw `pos`; the beat dialog proposes `clamp(Number(pos) + 2, 0, 100)` (2856).

Callers: `render()` (1817), map station click (3206), `data-goto` click (3209: sets `ui.sel = {t:'f', fid, id}` and
`ui.fic = fid`, then `drawMap(); renderDetail(); revealSel()`), `zoomTo` (2079).

### 3.2 `renderTab()` (2163-2167) - page
Markup (315-322): `#tabs` (role tablist) with five `<button class="tab" role="tab" data-tab="X" id="t-X">` -
`scores` "Scores", `matrix` "Beat matrix", `characters` "Characters", `analysis` "Analysis", `sources` "Sources";
`<div id="tabBody" role="tabpanel">`.
1. Every `#tabs .tab` gets `aria-selected = String(dataset.tab === ui.tab)`.
2. `#tabBody` gets `aria-labelledby = 't-' + ui.tab`.
3. `#tabBody.innerHTML = ({scores: tabScores, matrix: tabMatrix, characters: tabChars, analysis: tabAnalysis, sources: tabSources}[ui.tab] || tabScores)()`.
   An unknown `ui.tab` renders Scores but leaves every tab unselected and `aria-labelledby="t-<unknown>"` (golden `renderTabUnknown`).

Tab routing (outside this block, keep): tab click (3211) sets `ui.tab`, `history.replaceState(null, '', '#' + tab)`,
`renderTab()`; `hashchange` (3347) and boot (3357) accept only `scores|matrix|characters|analysis|sources`; a hero tile
click (3208) sets `ui.fic`, `ui.tab = 'scores'`, `render()`, scrolls `#tabs` into view (no hash update). The claude.ai
`hot.tab` restore (3358, 3375) drops (the hash already restores the tab after a reload).

Re-render triggers (keep their equivalents): `render()` after any project change (1817); job changes flagged `big`
re-render the tab only when it is `sources` or `scores`, through `keepFocus` (2677); after a run-dialog enqueue on
`sources` (2932); every 60 s after the server probe when on `sources` and no dialog is open (3366). Small job changes only
refresh `[data-jl]` lines (`updJobDyn` 2703-2711, also every 1 s while a job is running or waiting, 2712).

### 3.3 `meter(label, v, txt)` (2168) - page
`<div class="mrow"><span>{label}</span><div class="mtrack"><i style="width:{clamp(v, 0, 1) * 100}%"></i></div><span class="n">{txt || pct(v)}</span></div>`
`label` is not escaped (only constants are passed). `txt` overrides the percentage when truthy (`'0/0'` and `'0 pts'` are truthy strings).

### 3.4 `tabScores()` (2169-2182) - page
`fs = fics()` (all fics incl. hidden lanes, `ficIds` order), `o = orig()`, `de = defEng()`.
- `!o || !o.an`: `<p class="lede">Analyse the original first; scores compare each fanfic against its beats.</p>` (also when there is no original at all).
- no fics: `<p class="lede">No fanfics yet. <button class="btn sm pri" type="button" data-act="addfic">Add a fanfic</button></p>`.
- Per fic, `s = SC[f.id]`:
  - **no score** (2175):
    `<div class="srow"><div><h3>{esc(f.title)}</h3><p class="meta">{esc(f.author || '')}</p></div><div><p class="note">{f.an ? 'This fanfic needs comparing with the current original.' : 'Not analysed yet.'}</p><p class="jline" data-jl="{esc(f.id)}" hidden></p><p style="margin-top:8px">{button}</p></div></div>`
    `button` only when `P.sample || !pendingJob(P.id, f.id)`: `f.an` -> `<button class="btn sm" type="button" data-act="realign" data-sid="{esc(f.id)}">Compare again</button>`,
    else `<button class="btn sm" type="button" data-act="analyse" data-sid="{esc(f.id)}" data-eng="{de}" data-model="{esc(defModel(de))}">Analyse with {esc(ENG[de].short)}</button>`.
    The `jline` is rendered empty and hidden; `updJobDyn` fills it later (section 9, quirk Q4).
  - **scored** (2176-2179):
    `div = s.div ? 'First departure: beat ' + canonNum(s.div.id) + ', “' + esc(s.div.title) + '” (' + REL[s.divRel].label.toLowerCase() + ') at ' + Math.round(s.div.pos) + '% of canon.' : 'No departure from canon beats.'`
    (divRel is `altered`, `inverted` or `omitted` -> "altered", "inverted", "dropped").
    ```
    <div class="srow"><div><h3>{esc(f.title)}</h3><p class="meta">{esc(f.author || 'Unknown author')} · {f.an.events.length} beats</p><div class="big">{pct(s.overall)}<small>similar overall</small></div><p class="note" style="margin-top:8px">{div}</p></div>
        <div><div style="font-size:14px">Canon beats: {c.same} same, {c.altered} altered, {c.inverted} inverted, {c.omitted} dropped; {c.new} new beats added</div>{segBar(s, 'seg')}
        <div class="meters">{meters}</div></div></div>
    ```
    Meters in order: `('Beats kept (weighted)', s.retention)`, `('Major beats kept', s.majT ? s.majK / s.majT : 0, s.majK + '/' + s.majT)`,
    `('Order preserved', s.order)`, `('Motivations', s.motives)`, `('Characters', s.chars)`, `('Invented beats', s.invention)`,
    `('Pacing shift', clamp(s.drift / 50, 0, 1), Math.round(s.drift) + ' pts')`. No plural handling ("1 new beats added", "1 beats").
    `segBar(s, 'seg')` (1842): `<div class="seg" aria-hidden="true">` + for `[same,same],[altered,alt],[inverted,inv],[omitted,om]`
    with a non-zero count `<i style="flex:{n};background:var(--{token})"></i>` + `</div>`.
- Wrapper: `<div class="sec"><h2>How close each fanfic stays to the original</h2><p class="lede">Similarity weighs kept beats (major beats count double, small details half), their order, characters' motivations and traits, and how much is invented. Pacing shift is the average distance between where a beat falls in canon and in the fic.</p>{rows}</div>{howHtml()}`

### 3.5 `howHtml()` (2183-2191) - page
Static `<details class="how"><summary>How the scores are worked out</summary>` with a 5-item list (Beats kept 1 / 0.6 / 0.3 / 0,
major double, details half; Order preserved = share of pairs of kept beats in canon order; Motivations and Characters with
protagonists and antagonists counting double; Invented beats; `Similarity overall = 40% beats kept + 10% order + 20%
motivations + 15% characters + 15% (1 − invented).`) and a paragraph naming the engines: "Beat matches come from a language
model's reading of both stories (Claude, the Claude API or a local Ollama model), or from word and concept overlap in quick
offline mode, which is approximate. Any match can be corrected with “Edit or rematch”." Copy lines 2184-2190 verbatim.
Facts the text states that Python's scoring must keep true: `RELW {same 1, altered .6, inverted .3}`, `WEIGHTW {major 2, minor 1, detail .5}`,
overall `.4/.1/.2/.15/.15`. (The text says "protagonists and antagonists" double; the code also doubles roles matching
`deuter` and `love`, 1791. Not a port issue.) Used at the end of Scores (2181) and Analysis (2247).

### 3.6 `tabMatrix()` (2192-2206) - page
- `!o || !o.an`: `<p class="lede">Analyse the original to build the matrix.</p>`.
- `fs = fics()` (all, incl. hidden).
- Head: `<tr><th class="n">#</th><th>Canon beat</th><th>Weight</th><th class="n">At</th>` + per fic `<th>{esc(trunc(f.title, 28))}</th>` + `</tr>`.
- One row per canon event `e` (index `i`), class `maj` (major) / `det` (detail) / `''`:
  `<tr class="{cls}"><td class="n">{i + 1}</td><td>{esc(e.title)}</td><td>{e.weight === 'detail' ? 'detail' : e.weight}</td><td class="n">{Math.round(e.pos)}%</td>` + cells + `</tr>`
  (the weight cell prints the raw weight, unescaped). Cells per fic: no score -> `<td class="note">n/a</td>`;
  `st = s.status[e.id] || 'omitted'`; omitted -> `<td>{relChip('omitted')}</td>`; else `fe` = fic event with `id === s.best[e.id]` and
  `<td>{relChip(st)} <span class="note" style="white-space:nowrap">at {Math.round(fe.pos)}%</span></td>` (throws if `best` names a missing event; section 8).
- Foot row 1 "New beats in fic": `<tr><td></td><td><b>New beats in fic</b></td><td></td><td></td>` + per fic: no score -> `<td></td>`;
  else `nb` = fic events with `!b || !b.o || b.rel === 'new'` (`b = f.al.beats[x.id]`), cell `<td><b>{nb.length}</b>` +
  (non-empty: `<div class="note">{nb.map(x => esc(trunc(x.title, 34))).join('; ')}</div>`) + `</td>`.
  **This is not the same rule as `counts.new`** (scoreFic also treats a dangling `b.o` as new): golden `dangling-canon-ref` shows 0 here and 1 in Scores.
- Foot row 2 (joined after `\n  `): `<tr><td></td><td><b>Similarity</b></td><td></td><td></td>` + per fic `<td><b>{SC ? pct(overall) : 'n/a'}</b></td>` + `</tr>`.
- Wrapper: `<div class="sec"><h2>Every canon beat, fic by fic</h2><p class="lede">Rows follow the original's beats in order; each column shows how a fanfic handles that beat and where it falls in the fic.</p><div class="scroll"><table class="tbl">{head}{body}{foot}</table></div></div>`.

### 3.7 `traitTags(kept, lost, added)` (2207-2209) - page
`<div class="tags">` + kept `<span class="tag">{esc(t)}</span>` + lost `<span class="tag lost">{esc(t)}</span>` + added `<span class="tag add">+ {esc(t)}</span>` + `</div>` (the div is emitted even when all are empty).

### 3.8 `CST` (2210) - both, and `statusChip(st)` (2211) - page
`CST = {faithful: ['same', 'Faithful'], changed: ['alt', 'Changed'], absent: ['om', 'Absent'], new: ['ink', 'New']}`.
`statusChip(st)` = `<span class="rel {st === 'absent' ? 'omitted' : st === 'new' ? 'new' : ''}" style="--c:var(--{CST[st][0]})"><i></i>{CST[st][1]}</span>`
(class is `"rel "` with a trailing space for faithful/changed). An unknown `st` throws (`CST[st]` undefined).

### 3.9 `tabChars()` (2212-2231) - page
- `!o || !o.an`: `<p class="lede">Analyse the original to compare characters.</p>`.
- `fs = fics().filter(f => SC[f.id])` - **only fics with a score** (analysed, compared, alignment not stale).
- Overview (when `fs` non-empty), one row per canon character `c` in `o.an.chars` order:
  `<div class="scroll"><table class="tbl"><tr><th>Canon character</th>{per fic <th>{esc(trunc(f.title, 26))}</th>}</tr>` + rows + `</table></div>`;
  row `<tr><td><b>{esc(c.name)}</b><div class="note">{esc(c.role)}</div></td>{cells}</tr>`; cell: `a` = first `f.al.chars` entry with `a.o === c.id`;
  none -> `<td></td>`; else `fc` = fic character `a.f` (if set) and
  `<td>{statusChip(a.status)}{fc && fc.name !== c.name ? '<div class="note">as ' + esc(fc.name) + '</div>' : ''}{a.f ? '<div class="note" style="white-space:nowrap">motive ' + pct(a.motiveSim) + ' · traits ' + pct(a.traitSim) + '</div>' : ''}</td>`.
  Empty `fs`: `<p class="note">Analyse a fanfic to compare its characters.</p>` (even when fics are analysed but not compared).
- Detail: `cur = fs.find(f => f.id === ui.fic) || fs[0]` (falls back to the first compared fic when `ui.fic` is null or not compared). For each `a` in `cur.al.chars` **in stored order** (LLM order, then absent canon characters, then new fic characters, as `cleanAl`/`quickAlign` build it):
  - `oc` = canon character `a.o`, `fc` = fic character `a.f`.
  - `side(c, label, tags)` (2222): `c` present ->
    `<div><div class="role">{label}</div><h4>{esc(c.name)} <span class="role">{esc(c.role)}</span></h4>{tags}<ul>{c.motives.map(m => '<li>' + esc(m) + '</li>').join('') || '<li class="note">No motivation stated</li>'}</ul>{c.arc ? '<p class="note" style="margin-top:6px">' + esc(c.arc) + '</p>' : ''}</div>`;
    absent -> `<div><div class="role">{label}</div><p class="note" style="margin-top:6px">{label === 'Canon' ? 'Not in the original' : 'Does not appear'}</p></div>`.
    `label` is inserted **unescaped**; the fic label is `'In “' + trunc(cur.title, 30) + '”'` (section 9, bug B1).
  - `ocTags = oc ? traitTags(oc.traits, [], []) : ''` (all canon traits plain).
  - Fic tags: if `a.kept`, `a.lost`, `a.added` are all empty, use `{kept: [], lost: [], added: fc ? fc.traits : []}` (every fic trait shown as "+ new"; golden `char-no-breakdown`); else `traitTags(a.kept, a.lost, a.added)`. `fcTags = fc ? ... : ''`. (`lost` = canon traits shown struck through in the fic column.)
  - Card: `<div class="ccard"><div style="display:flex;flex-wrap:wrap;gap:8px 12px;align-items:center">{statusChip(a.status)}<b>{esc(oc ? oc.name : fc ? fc.name : '')}</b></div><div class="cc">{side(oc, 'Canon', ocTags)}{side(fc, 'In “…”', fcTags)}</div>{foot}</div>`;
    `foot`: `a.o && a.f` -> `<div class="cfoot"><span class="minim">Motives <span class="mtrack"><i style="width:{a.motiveSim * 100}%"></i></span> {pct(a.motiveSim)}</span><span class="minim">Traits <span class="mtrack"><i style="width:{a.traitSim * 100}%"></i></span> {pct(a.traitSim)}</span>{a.note ? '<span>' + esc(a.note) + '</span>' : ''}</div>` (widths **not clamped**);
    else `a.note` -> `<div class="cfoot"><span>{esc(a.note)}</span></div>`; else `''`.
  - Section: `<div class="sec"><h2>Characters in “{esc(cur.title)}”</h2><div class="seg-ctl">{per fic in fs: <button type="button" data-fic="{esc(f.id)}" aria-pressed="{f.id === cur.id}">{esc(trunc(f.title, 30))}</button>}</div><p class="lede">Struck-through traits are canon traits the fic drops; outlined ones are new.</p><div class="cgrid">{cards}</div></div>`.
- Result: `<div class="sec"><h2>Who survives the adaptation</h2><p class="lede">Each canon character's counterpart in every fanfic, including role swaps in alternate universes, with how closely their motivation and traits match.</p>{overview}</div>{detail}`.
- `data-fic` click (3212): `ui.fic = id; render()` (whole page: also changes the highlighted lane on the map).

### 3.10 `themeTags(list, cls = '')` (2232) - page
Non-empty: `<span class="tags" style="display:inline-flex">` + `<span class="tag {cls}">{esc(t)}</span>`... + `</span>` (class `"tag "` when `cls` is empty); empty/missing: `<span class="note">none</span>`.

### 3.11 `tabAnalysis()` (2233-2248) - page
- `!o || !o.an`: `<p class="lede">Analyse the original to see its structure.</p>`.
- Canon block: `maj` = major events; `fnCount` = count per `e.fn` in first-appearance order (events order).
  ```
  <div class="sec"><h2>The original: {esc(o.title)}</h2><div class="two"><div>{an.logline ? '<p class="logline">' + esc(an.logline) + '</p>' : ''}<p>{esc(an.summary)}</p><p style="margin-top:10px"><b>Themes:</b> {themeTags(an.themes)}</p><p class="note" style="margin-top:10px">{events.length} beats ({maj.length} major), {an.chars.length} characters. {entries.map(([k, v]) => v + ' ' + esc(k)).join(', ')}.</p></div>
    <div><h4 style="font-size:15px;margin-bottom:4px">Major beats</h4><ol class="blist">{maj.map(e => '<li><b>' + esc(e.title) + '</b> <span class="note">' + esc(e.fn) + ', ' + Math.round(e.pos) + '%</span></li>')}</ol></div></div></div>
  ```
  (With no events the stats line ends "characters. ." - golden `no-canon-events`.)
- One block per fic in `fics()` (all, incl. hidden), `s = SC[f.id]`:
  - `!f.an`: `<div class="fblock"><h3 style="font-size:20px">{esc(f.title)}</h3><p class="note">Not analysed yet.</p></div>`.
  - else (`al = f.al`, may be null or stale):
    ```
    <div class="fblock"><h3 style="font-size:20px">{esc(f.title)}{s ? ' <span class="note" style="font-weight:600">' + pct(s.overall) + ' similar</span>' : ''}</h3><p class="meta">{esc(f.author || 'Unknown author')} · {engineLabel(f)}</p>
        <div class="two" style="margin-top:10px"><div>{f.an.logline ? '<p class="logline" style="font-size:18px">' + esc(logline) + '</p>' : ''}<p>{esc(verdictFor(f, s))}</p>{departure}</div>
        <div>{themes}<p style="margin-top:10px">{esc(f.an.summary)}</p></div></div></div>
    ```
    `departure`: `al && al.divergence` -> `<p style="margin-top:8px"><b>Where it departs:</b> {esc(al.divergence)}</p>`;
    else `s && s.div` -> `<p style="margin-top:8px"><b>First departure:</b> beat {canonNum(s.div.id)}, “{esc(s.div.title)}” ({REL[s.divRel].label.toLowerCase()}).</p>`; else `''`.
    **A stale `al` still shows its `divergence` and (through `verdictFor`) its `verdict`** (golden `stale-fb`).
    `themes`: `al && !al.stale` -> `<p><b>Themes kept:</b> {themeTags(al.themes.shared)}</p><p style="margin-top:6px"><b>Dropped:</b> {themeTags(al.themes.dropped, 'lost')}</p><p style="margin-top:6px"><b>Added:</b> {themeTags(al.themes.added, 'add')}</p>`;
    else `<p class="note">Compare with the original to see theme changes.</p>`.
    `engineLabel(f)` is inserted unescaped (bug B2). `verdictFor` may return `''` (empty `<p></p>`).
- Result: `canon + (blocks ? '<div class="sec"><h2>The fanfics against it</h2>' + blocks + '</div>' : '') + howHtml()`.

### 3.12 `engineLabel(s)` (2249-2253) - page
```
if (!s.an) return 'not analysed';
e = { claude: 'analysed with Claude', api: 'analysed with the Claude API', ollama: 'analysed with Ollama',
      quick: 'quick offline analysis (approximate)', sample: 'example analysis written for this page' }[s.engine] || 'analysed';
return e + (s.model && isSrvEng(s.engine) ? ' (' + s.model + ')' : '') + (s.analyzedAt && s.engine !== 'sample' ? ' ' + fmtWhen(s.analyzedAt) : '');
```
`isSrvEng(e) = e === 'api' || e === 'ollama'` (the model shows only for those two; quick ignores a stored model).
Null or unknown engine with an analysis gives `'analysed'` plus the date (golden `engine-null-or-unknown`). The result is
**not escaped** and is inserted raw by tabAnalysis (2243) and tabSources (2262) (bug B2: a model name with `<` breaks the page).
`fmtWhen` = `toLocaleString(undefined, {dateStyle:'medium', timeStyle:'short'})` in the browser's locale and zone
(golden recorded with `en-US`, `UTC`: "Dec 2, 2026, 9:30 AM").

### 3.13 `tabSources()` (2254-2271) - page
`o = orig()`, `de = defEng()`, `dm = defModel(de)`.

`card(s)` (2256-2264), for the original (if any) then each fic in `fics()`:
- `isO = s.role === 'original'`;
- `stale = !isO && s.an && (!s.al || s.al.stale) && o && o.an` (also true for a fic that was analysed but never compared, or whose compare failed: golden `fc-analysed-not-compared`);
- `edited = s.an && s.textEdited && s.analyzedAt && s.textEdited > s.analyzedAt` (**string** comparison of ISO timestamps);
- `pend = !P.sample && pendingJob(P.id, s.id)` (first live job - queued/running/waiting - for this story in queue order);
- `jl = storyJobText(s.id)` (`''` for the example; see 6.4 for the texts).

```
<div class="src"><div><div class="note">{isO ? 'Original' : 'Fanfic'} · {wordCount(s.text).toLocaleString()} words · {engineLabel(s)}</div><h3>{esc(s.title)}{s.author ? ' <span class="note" style="font-weight:400">by ' + esc(s.author) + '</span>' : ''}</h3>{beatsLine}{stale && !pend ? warnStale : ''}{edited && !pend ? warnEdited : ''}<p class="jline{/^Last .* failed/.test(jl) ? ' bad' : ''}" data-jl="{esc(s.id)}"{jl ? '' : ' hidden'}>{esc(jl)}</p></div>
    <div class="acts">{buttons}</div></div>
```
- `beatsLine` (if `s.an`): `<p class="note">{n} beats ({major} major, {detail} small details), {an.chars.length} characters</p>` (no plurals: "1 small details").
- `warnStale` = `<p class="warn">The original changed since this was compared. Compare again to refresh its matches.</p>`;
  `warnEdited` = `<p class="warn">The text was edited after the last analysis.</p>`.
- Buttons, in order:
  1. `<button class="btn sm" type="button" data-act="edittext" data-sid="{sid}">Edit text</button>`
  2. if `pend`: `<button class="btn sm" type="button" data-act="jobs">Show in queue</button>`; otherwise:
     `<button class="btn sm{s.an ? '' : ' pri'}" type="button" data-act="analyse" data-sid="{sid}" data-eng="{de}" data-model="{esc(dm)}">{s.an ? 'Re-analyse' : 'Analyse'} with {esc(ENG[de].short)}</button>`,
     `<button class="btn sm" type="button" data-act="runopts" data-kind="analyse" data-sid="{sid}">Options…</button>`,
     if `de !== 'quick'`: `<button class="btn sm" type="button" data-act="analyse" data-sid="{sid}" data-eng="quick">Quick analyse</button>` (no `data-model`),
     if `!isO && s.an && o && o.an`: `<button class="btn sm" type="button" data-act="realign" data-sid="{sid}">Compare again</button>`;
  3. fics only (also while pending): `<button class="btn sm danger" type="button" data-act="removefic" data-sid="{sid}">Remove</button>`.
- `llmOK = ['claude', 'api', 'ollama'].some(e => engState(e).ok)` (Ollama counts when reachable even without a chosen model).
- `engNote`:
  - `llmOK`: `Analyses run with <b>{esc(engDesc(de, dm))}</b>. Each one joins the <button class="linkbtn" type="button" data-act="jobs">queue</button>, so you can line up several slow analyses and keep working. <button class="linkbtn" type="button" data-act="engines">Change engines</button>`
    (`engDesc(e, m) = ENG[e].short + (isSrvEng(e) ? ' · ' + (m || srvDefModel(e) || 'default model') : '')`; `ENG` short names: `Claude`, `Claude API`, `Ollama`, `Quick`).
  - `aiState === 'checking'`: `Checking which analysis engines are available…`
  - else: `Only quick offline analysis is available here. To read stories with a model, run the local server for the Claude API or Ollama, or open this page on claude.ai. <button class="linkbtn" type="button" data-act="engines">How to set up engines</button>` (wording must change, section 9).
- `todo = [o, ...fics()].filter(s => s && !s.an && s.text.trim() && (P.sample || !pendingJob(P.id, s.id)))`.
- Result:
  `<div class="sec"><h2>Texts in this project</h2><p class="lede">{engNote}</p>{o ? card(o) : ''}{fics().map(card)}<p style="margin-top:16px;display:flex;flex-wrap:wrap;gap:8px"><button class="btn pri" type="button" data-act="addfic">Add fanfic</button><button class="btn" type="button" data-act="queueall" {todo.length ? '' : 'disabled'}>Analyse all not yet analysed{todo.length ? ' (' + todo.length + ')' : ''}</button><button class="btn" type="button" data-act="realignall" {fics().some(f => f.an) && o && o.an ? '' : 'disabled'}>Compare all again</button><button class="btn danger" type="button" data-act="delproject">{P.sample ? 'Close example' : 'Delete project'}</button></p></div>`

Claude.ai parts that drop in the Python version: the `claude` entry in `llmOK`, the `aiState === 'checking'` source (replace
by "engine status not loaded yet" while the page waits for the server's first engine status), the "open this page on claude.ai"
advice, and `ENG.claude` as a default engine. `engineLabel` keeps the `claude` label for stored data.

---

## 4. Derived data: what comes from Python versus pure formatting

| Value | Used by | Port source |
|---|---|---|
| Score per fic `SC[fid]` (null = not analysed / not compared / alignment stale): `overall, retention, order, motives, chars, invention, drift, counts.{same, altered, inverted, omitted, new}, majT, majK, status{canonEid: rel}, best{canonEid: ficEid}, div, divRel` | pickDefault, renderDetail, tabScores, tabMatrix, tabChars (which fics), tabAnalysis | **Python** (`scoreFic`). `div` sent as the canon event id; the page looks up `title`/`pos` in the original's events (it is always a canon event). |
| Verdict sentence per fic (`verdictFor`: `al.verdict` if non-empty, even when stale, else generated from the score, else `''`) | tabAnalysis | **Python** (also used by the Markdown export). |
| Analyses `an` (events with `id, pos, weight, fn, title, summary, chars, drivers, outcome`; `chars` with `id, name, role, traits, motives, arc`; `summary, logline, themes`) | all views | **Python** (stored data; engines). |
| Alignment `al` (`beats{ficEid: {o, rel, sim, note}}`, `omitted{canonEid: note}`, `chars[{o, f, status, traitSim, motiveSim, kept, lost, added, note}]`, `themes{shared, dropped, added}`, `divergence`, `verdict`, `stale`) | renderDetail, tabMatrix, tabChars, tabAnalysis, tabSources | **Python**. `al.stale` is set by Python (original re-analysed, or a compare that raced a re-analysis). |
| Story metadata `role, title, author, engine, model, analyzedAt, textEdited` | tabScores, tabAnalysis, tabSources | **Python** (stored). |
| Word count per story (`wordCount(text)`) and "has text" (`text.trim() !== ''`) | tabSources (`… words`, `todo`) | **Python should send `words` and `hasText`** so the page need not download full texts; or send `text` and keep `wordCount` on the page. |
| Pending job per story (`pendingJob(pid, sid)`: first job with status queued/running/waiting for that story, in queue order `(ord, id)`) with `kind, status, eng, model, step, error, stitle` | tabScores (hide buttons), tabSources (`pend`, `Show in queue`, warnings), `storyJobText` | **Python** (queue). |
| Last failed job per story (`lastFailed(pid, sid, story.analyzedAt)` rule, 2318-2323) with `kind, error` | `storyJobText` -> jline text and `bad` class | **Python** (queue rule). Send it per story; the page keeps the wording. |
| Engine state: per engine `ok`/`why`, default engine and model, server default model per engine | tabScores and tabSources buttons, engNote | **Python** (`/api/config` equivalent). Default engine/model may stay in page localStorage (open question). |
| `sample` flag (the open project is the built-in example) | tabScores, tabSources | **Python** (project state). |
| `hidden` lanes | pickDefault, renderDetail (`visFics`) | **Python** (stored project field); page sends toggles. |
| canon beat number `canonNum(id)` = index + 1 in `o.an.events` | renderDetail, tabScores, tabAnalysis | page (formatting; order comes from Python) |
| Matches of a canon beat (fic events whose `al.beats[x].o === e.id`) | renderDetail | page lookup |
| "New beats in fic" list (`!b || !b.o || b.rel === 'new'`) | tabMatrix footer | page lookup (keep this rule; it differs from `counts.new`) |
| `fnCount`, major-beat list, beat counts by weight, character counts | tabAnalysis, tabSources | page aggregation |
| `stale` / `edited` warning conditions, `todo` list, button enablement | tabSources | page, from the fields above |
| `pickDefault`, `validSel`, `ui.fic` fallback | detail, characters | page (view state) |
| Labels and chips: `REL`, `CST`, `WLBL`, `ENG.short`, `engineLabel`, `howHtml`, all prose | all | page (Python owns `REL.label` and `CST` labels for exports) |
| Number formatting: `pct`, `Math.round`, `toLocaleString`, `fmtWhen`, `trunc` | all | page (JS) |

---

## 5. Buttons in this area and what they ask Python to do

Click handler 3204-3238; data attributes must stay as listed (`keepFocus` 2668-2672 re-focuses by `data-act` + `data-sid` + `data-eng`
after a re-render, and `[data-jl]` lines are refreshed by `updJobDyn`).

| Element | Emitted by | Today (handler line) | Python version |
|---|---|---|---|
| `data-goto="f|fid|eid"` | renderDetail canon list | select fic beat, `ui.fic = fid` (3209) | page only |
| `data-tab` | `#tabs` markup | switch tab, update hash (3211) | page only |
| `data-fic` | tabChars seg control | `ui.fic = fid; render()` (3212) | page only |
| `data-act="editbeat" data-sid data-eid` | renderDetail | open beat dialog (3236, `openBeatDlg` 2848) | dialog area; save/delete beat calls Python with a staleness token |
| `data-act="addbeat" data-sid data-pos` | renderDetail | open beat dialog for a new beat at `pos + 2` (3237) | same |
| `data-act="addfic"` | tabScores (no fics), tabSources | open story dialog, only if an original exists (3221) | dialog area -> "add fanfic" call |
| `data-act="analyse" data-sid data-eng [data-model]` | tabScores, tabSources | `enqueue('analyse', sid, {eng: dataset.eng || defEng(), model: dataset.model != null && eng !== 'quick' ? dataset.model : undefined})` (3222). An empty `data-model` means "server default model" | POST analyse job `{pid, sid, eng, model}` |
| `data-act="runopts" data-kind="analyse" data-sid` | tabSources | open run-options dialog (3223) | dialog area |
| `data-act="realign" data-sid` | tabScores, tabSources | `enqueue('compare', sid)` with the default engine/model (3224) | POST compare job `{pid, sid}` (default engine) |
| `data-act="queueall"` | tabSources | enqueue `analyse` (default engine, `quiet`) for `[original, ...fics]` with `!an && text.trim() && (sample || no pending job)`, in that order; toast `"{n} analysis/analyses queued with {engDesc}."` (3225-3230) | one bulk call or the page loops; the count is shown |
| `data-act="realignall"` | tabSources | enqueue `compare` for every fic with `an` (not filtered by pending; duplicates are absorbed by the queue), toast `"{n} comparison(s) queued with …"` (3225-3230) | same |
| `data-act="jobs"` | tabSources (`Show in queue`, `queue` link) | open the queue panel (3232) | page |
| `data-act="engines"` | tabSources engNote | open engine settings (3231) | page (settings come from Python) |
| `data-act="edittext" data-sid` | tabSources | open story dialog in edit mode (3233) | dialog area; needs the story text from Python |
| `data-act="removefic" data-sid` | tabSources | confirm "Remove this fanfic?" / "“{title}” and its analysis will be removed from this project. You can undo straight after." / "Remove"; then (not example) cancel its jobs (`jobCmd('cancelwhere', null, {pid, sid})`), `mutate` (undoable) removing it from `ficIds` and `stories`; toast "Removed. Undo is above the map." (3234) | DELETE fic `{pid, sid, rev}`: server cancels the story's jobs, removes it, records an undo step |
| `data-act="delproject"` | tabSources | example: open the newest project or toast "This is the example. Create a project with New project."; else `deleteProject()` (3235, 3060-3071) | core area |

On the example project (`P.sample`), `enqueue` first materializes it into a real project (2358) and `removefic` does
too (via `mutate`): the server must turn the example into a new project on the first job or edit request and return the
new `pid` (core.md 4.4).

---

## 6. State the page needs (proposed shapes; the API spec decides names)

### 6.1 Project view
`{id, rev, sample, name, originalId, ficIds, hidden, stories: {sid: {id, role, title, author, engine, model, analyzedAt, textEdited, an, al, words, hasText}}}`
(`text` only on demand for the edit dialog, unless the design ships it anyway). Timestamps in `toISOString()` format (the page compares them as strings).

### 6.2 Scores and verdicts
`scores: {fid: score | null}` for every id in `ficIds`; `verdicts: {fid: string}`. NaN never crosses the wire (send `null`; `pct(null)` is `0%`, `null * 100` is `0`).

### 6.3 Normalised values (so the page cannot crash)
`al.beats[*].rel` in `same|altered|inverted|new`; `al.chars[*].status` in `faithful|changed|absent|new`; `score.divRel` in
`altered|inverted|omitted|null`; `score.best` values are existing fic event ids; `event.weight` in `major|minor|detail`.

### 6.4 Job state per story
`jobs: {sid: {pending: {id, kind, status, eng, model, step, error, stitle} | null, lastFailed: {kind, error} | null}}`, refreshed
by push. The page keeps `storyJobText` (2645-2651) wording:
- running: `{jobTitle(j, true)}: {j.step || 'starting…'}` where `jobTitle` = `Analysing|Comparing “{trunc(stitle, 44)}”`;
- waiting: `Waiting to retry: {j.error || ''}`;
- queued: `Queued: {analysis|comparison} with {engDesc(j.eng, j.model)}.`;
- else last failed: `Last {analysis|comparison} failed: {error}`; else `''`. Example project: always `''`.
The `bad` class is `/^Last .* failed/.test(text)`; if Python ever generates the text, send a `failed` flag instead.
Live step changes must reach `[data-jl]` lines at least as often as today (every 1 s while running or waiting).

### 6.5 Engine state
`{api: {ok, why?}, ollama: {ok, why?}, quick: {ok: true}, defaultEngine, defaultModel: {api, ollama}, serverDefaultModel: {api, ollama}, loaded}`.
`defEng()` rule (1218): stored preference if usable (`engDefOK`: ok, and for Ollama a chosen or server-default model), else the first of
`api`, `ollama` that qualifies, else `quick`. A stored `claude` preference must fall back. `loaded: false` drives the "Checking…" note.

### 6.6 Push events that re-render these views
Project changed (any story/alignment/score change, from this tab, another tab or a job) -> `render()` (detail + tab);
jobs changed `big` -> re-render Scores/Sources tab and hero; jobs progress -> refresh `[data-jl]`; engine status changed ->
re-render Sources; story re-analysed in the open project -> `ui.sel = null`.

---

## 7. Behaviours of dropped browser machinery relevant to this area

- Several tabs on one project: today each tab re-renders from its merged copy of the project (BroadcastChannel + field
  merge). Python: the server is the single writer; every edit from these views (remove fic, queue jobs, beat edits)
  carries the project `rev`; every tab gets a push and re-renders. A tab must never overwrite another tab's edit.
- Jobs survive reloads and keep running: the Sources/Scores job lines and "Show in queue" buttons read the persisted
  queue (IndexedDB today). Python: the job list lives in the server and is sent on load and by push.
- "Another tab runs the queue" (`Q.leader`): not visible in this area; with Python there is one runner.
- claude.ai engine (`aiState`, `window.claude`): only its labels and the "checking" note appear here (3.13).

---

## 8. Edge cases and invariants (recorded in golden-tabs.json)

1. No original (`no-original`): detail hidden; Scores "Analyse the original first…"; Sources lists fics only; `Analyse all` still counts.
2. Original not analysed (`orig-unanalysed`): detail hidden; the four other tabs show their "Analyse the original…" lede; Sources shows no stale warnings (they need `o.an`), `Compare all again` disabled.
3. No canon events (`no-canon-events`): detail "Select a station…"; Scores "No departure from canon beats.", `0/0`, order 0%; Analysis "0 beats (0 major), N characters. ." with an empty major list.
4. No fics (`no-fics`): Scores lede with Add button; matrix has only the four fixed columns; Characters "Analyse a fanfic…"; detail "Add a fanfic to see how it treats this beat."
5. All lanes hidden (`hidden-all`): detail list empty -> "Add a fanfic…"; pickDefault then depends only on weight and zoom.
6. Stale alignment (`stale-fb`): fic counts as unscored everywhere (Scores "needs comparing", matrix `n/a`, excluded from Characters, fic-beat detail "needs comparing"), but Analysis still prints its `divergence` and `verdict`; Sources shows the stale warning unless a job is pending.
7. Split canon beat (`split-beat`): every fic beat pointing at it is listed.
8. Dangling `o` (`dangling-canon-ref`): fic detail shows "New in fic" with the note; matrix footer counts it as not new; `counts.new` counts it.
9. `majT = 0` (`zero-major`): meter value 0, text `0/0`.
10. Unanalysed fic with blank text (`fc-unanalysed-no-text`): not in `todo`.
11. Pending job on the example: impossible (no jobs until materialized); the `P.sample ||` guards skip the queue lookups.
12. `ui.fic` null or pointing at an uncompared fic: Characters falls back to the first compared fic.
13. Escaping (`html-escape`): titles, authors, themes are escaped except in B1-B3 (section 9).
14. Ordering: `ficIds` order for columns, rows, cards; `o.an.events` order for canon numbers and matrix rows; `al.chars` order for character cards; `o.an.chars` order for overview rows; `fnCount` first appearance.
15. Exceptions abort the whole render: `relChip`/`statusChip` with an unknown value, `REL[s.divRel]` with an unknown divRel, tabMatrix with a `best` id that is not a fic event. Python must keep the 6.3 invariants (including for imported files).

---

## 9. Deliberate changes for the Python version, bugs and quirks

Wording that must change (decide the text; the rest of the HTML stays identical):
- W1 `howHtml` (2190): "(Claude, the Claude API or a local Ollama model)" -> the engines the Python program has ("the Claude API or a local Ollama model").
- W2 `tabSources` engNote fallback (2268): "run the local server for the Claude API or Ollama, or open this page on claude.ai" no longer applies (the page is always served by the Python program); e.g. "To read stories with a model, add a Claude API key or start Ollama." Keep the `data-act="engines"` button.
- W3 `engNote` "checking" branch: driven by "engine status not loaded yet" instead of `aiState`.

Bugs (fix deliberately; the golden shows today's output):
- B1 `tabChars` 2222/2226: the fic column label `In “{trunc(cur.title, 30)}”` is inserted unescaped (HTML in a title is rendered). Fix: `esc` it.
- B2 `engineLabel` 2252: `s.model` is not escaped and the whole label is inserted raw (2243, 2262). Fix: escape the model (or the label at the call sites).
- B3 `WLBL[e.weight] || e.weight` (2145, 2157) and the matrix weight cell (2196) print an unknown weight unescaped. Python normalises weights (6.3); also escape.

Quirks (keep unless the user decides otherwise):
- Q1 Matrix "New beats in fic" rule differs from `counts.new` for dangling matches (8.8).
- Q2 Analysis shows a stale alignment's divergence and verdict (8.6).
- Q3 Sources "The original changed since this was compared" also appears for a fic that was never compared or whose comparison failed.
- Q4 Scores renders the job line for an unscored fic hidden and empty; it only fills on the next `updJobDyn` (job change or the 1 s tick while a job runs/waits). Filling it at render time (as Sources does) is a harmless improvement.
- Q5 No plural handling: "1 beats", "1 small details", "1 new beats added", "keeps 1 canon beats".
- Q6 Unscored row meta shows `author || ''`, scored row `author || 'Unknown author'`.
- Q7 Character footer bar widths are not clamped (`a.motiveSim * 100`).
- Q8 An unknown `ui.tab` renders Scores with no tab selected.

---

## 10. Port risks

1. Rewiring: every read of `P`, `SC`, `Q`/`pendingJob`/`lastFailed`, `SRV`/`engState`/`defEng`/`defModel`, `aiState` and `lsGet` must go to server state; easiest is to keep the global names and function signatures and fill them from server responses, so the template code stays byte-identical.
2. Never recompute scores or verdicts on the page; but the page must handle `null` scores everywhere they are handled today.
3. `visFics()` (detail strip, pickDefault) versus `fics()` (all tabs): hidden lanes affect only the detail list and the default pick.
4. `tabChars` lists only scored fics; `tabAnalysis` and `tabMatrix` list all fics.
5. Data invariants of 6.3 or the page throws and nothing renders.
6. Timestamps must stay `toISOString()` strings (`edited` and `lastFailed` compare strings).
7. Keep `data-act`, `data-sid`, `data-eng`, `data-model`, `data-kind`, `data-eid`, `data-pos`, `data-goto`, `data-fic`, `data-jl` exactly (click handler, `keepFocus`, `updJobDyn`).
8. `data-model=""` means "use the server's default model"; the quick buttons carry no `data-model`; `realign`/`queueall`/`realignall` use the default engine and model.
9. Ollama is the default engine only once a model is chosen (`engDefOK`), but counts as "available" for the engNote without one.
10. Locale: `fmtWhen` and `toLocaleString()` use the browser locale; tests must pin it (golden: en-US, UTC).
11. Example project: the queue lookups are skipped (`P.sample ||`), the delete button reads "Close example", and the first job/edit converts it to a real project with a new id; the page must follow the id change.
12. Selection after pushes: keep `ui.sel` when still valid; clear it when the open project's story is re-analysed (ids are positional).
13. If Python generates any of these texts for exports, use JS rounding (`js_round`, core.md 2.4), not Python `round()`.

---

## 11. Golden harness (`tabs-harness/`)

Files (all in `/tmp/claude-0/s/774633803909/scratchpad/py/spec/tabs-harness/`):
- `load.mjs` - evaluates index.html lines 461-506, 508-786, 798-800, 1180-1221, 1763-1809, 1841-1842, 1884-1885,
  **2110-2271**, 2309-2323, 2633-2651 in node with stubbed `$`/`$$`/`document`/`localStorage`; options `{ls, srv, aiState}`
  set the default-engine keys, the server config (`SRV`) and the claude.ai state. It checks that those line anchors still match.
- `scenarios.js` - 28 scenarios (each a mutation of the example project plus queue/engine state): `example`,
  `example-api-ready`, `example-ollama-default-model`, `example-checking`, `example-claude-ready-legacy`, `jobs`,
  `failed-then-done`, `stale-fb`, `fc-unanalysed`, `fc-unanalysed-no-text`, `fc-unanalysed-pending`,
  `fc-analysed-not-compared`, `orig-unanalysed`, `no-original`, `no-fics`, `hidden-fa-fb`, `hidden-all`, `split-beat`,
  `dangling-canon-ref`, `engines-and-edits`, `engine-null-or-unknown`, `char-no-breakdown`, `char-renamed-and-note-only`,
  `html-escape`, `zero-major`, `no-canon-events`, `no-divergence-text`, `all-same`.
- `golden.mjs` -> `golden-tabs.json` (run `TZ=UTC LANG=en_US.UTF-8 node golden.mjs`). Per scenario: the project and
  jobs used, `scores` (with `div` as id), `verdicts`, `engine` (defEng, defModel, engState per engine), `storyJobText`
  and `engineLabel` per story, the HTML of the four tabs, Characters for `ui.fic` = null and each fic, `renderTab`
  ARIA results (valid and unknown tab), `pickDefault` per zoom, and `#detail` HTML/hidden state for every canon beat,
  every fic beat, the auto pick and two invalid selections.

Use: (a) Python tests compare the `scores`/`verdicts`/job-state values they send for the same project and jobs;
(b) after the page is rewired, load the new page code the same way with state built from the Python server's responses
for each scenario and compare HTML strings; the only expected differences are W1-W3 and B1-B3.

---

## 12. Page needs (summary)

1. Open-project view with stories' `an`, `al` (incl. `stale`), metadata, `words`, `hasText`, `sample`, `hidden`, `rev`.
2. Scores per fic (null when not scorable) with `status`, `best`, `counts`, meters, `div` id, `divRel`.
3. Verdict text per fic.
4. Per-story job state: pending job (kind, status, eng, model, step, error, title) and last failure (kind, error); live progress.
5. Engine state: availability per engine, default engine/model, server default models, loaded flag.
6. Actions: queue analyse (engine, model), queue compare (default engine), queue all unanalysed, compare all, remove fanfic (cancels its jobs, undoable), delete project / close example, open beat/story/run dialogs (their own endpoints), all with `rev` and example materialization.
7. Push: project changed, jobs changed (big/small), engine status changed, story re-analysed.
8. Story text on demand (edit dialog), not needed for these views if `words`/`hasText` are sent.

## 13. Open questions

1. Final wording for W1/W2 (engine names and the "only quick available" advice) in the Python version.
2. Does Python send raw job state per story (recommended; page keeps `storyJobText` wording) or ready-made job line text plus a `failed` flag?
3. Does the page receive full texts (then it computes word counts and `hasText`) or only `words`/`hasText`?
4. Where do the default engine and model live: page localStorage (as today, `cbm:engine`, `cbm:model:<eng>`) or Python settings shared by all tabs?
5. Fix B1-B3 (recommended) and Q4; keep or change Q1-Q3 (stale/never-compared wording, stale verdict display, matrix new-beat rule)?
6. Should the page derive matches, new-beat lists and counts from `al` (recommended; unchanged code) or should Python send a prepared view model?
