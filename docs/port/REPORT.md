# Canon Beat Mapper: the comparison report

This is the spec of the comparison report: a new export that shows, with detailed graphs and plain sentences, how each
fanfic differs from the original and from the other fanfics. Two builders implement it from this file alone. Where it
says "exactly", the text, numbers or order are checked by tests (section 8).

Contents: 1 Purpose. 2 Data and graphs. 3 Summaries. 4 Output formats. 5 Code layout. 6 Integration. 7 Size limits
and speed. 8 Tests. Appendix A: the example's expected values. Appendix B: validator runs. Review notes.

Words used here: **canon beat** = an event of the original's analysis (`o.an.events`), numbered from 1 in that list's
order (`scoring.canon_num`). **Fic beat** = an event of a fanfic's analysis. **Compared** = `score_fic(o, f)` is not
`None` (the fanfic is analysed, has a comparison and it is not stale). **Report order** = section 2.2. **Keeps** = the
fanfic's relation to the canon beat is `same` or `altered`; **turns around** = `inverted`; **drops** = no match
(`omitted`). **Matched** = the relation is `same`, `altered` or `inverted` (the canon beat has a best fic beat; kept or
turned around). `pct(v)` is `mapsvg.pct` (`Math.round(v * 100) + '%'`, half up). `R(e)` is the canon beat reference
`“{title}” (beat {num})`. `n` = number of compared fanfics, `t` = number of fanfics, `N` = number of canon beats.

---------------------------------------------------------------------------------------------------------------------

## 1. Purpose and audience

Readers: fanfic writers, readers and fandom researchers who compare several retellings of one story. They want to see,
without the program, (a) how far each fanfic strays from the original and where, (b) how the fanfics differ from each
other, and (c) sentences they can quote that are true to the data.

The report:

- covers every fanfic of the project, hidden lanes included, and every canon beat (zoom and the selected lane do not
  matter), like the existing reports;
- has nine graphs (section 2), each followed by its numbers as a table, and deterministic sentences (section 3);
- comes as one self-contained HTML file (`report`) or a ZIP bundle (`reportzip`: the HTML, a Markdown summary, every
  graph as a standalone SVG, the numbers as CSV and a README) (section 4);
- is exported from the page (two buttons in the Export dialog), the HTTP API (the existing export route) and the
  command line (`export --format report|reportzip`) (section 6);
- needs no network, no JavaScript and no new dependency: stdlib Python string building only.

What it is not: it does not replace the existing `html` report (map + tables, byte-equal to the browser version), and
it computes no new kind of score: every number comes from `story.an`, `story.al` and `scoring.score_fic`, plus three
measures defined here (beat agreement, beat disagreement, out-of-order beats), each with an exact formula.

---------------------------------------------------------------------------------------------------------------------

## 2. Data and graphs

### 2.1 Inputs and their edge cases

`build_report_data(p)` (5.2) reads the stored project `p` (as `exports.build_export` receives it: normalized, texts
included). It never changes `p`. The original must be analysed; otherwise the export is refused before this is
called (409 `not_analysed`, 6.1).

| Input | Rule |
|---|---|
| fanfic state | `not_analysed`: `not f.get('an')`. `not_compared`: has `an`, no `al`. `stale`: `al.stale` is true. `compared`: `score_fic(o, f)` is not None. Labels (exact): `Not analysed yet`, `Not compared yet`, `Needs comparing again`, `Compared`. |
| titles | story title `js_str(title)` if truthy else `Untitled fanfic` (original: `Untitled original`); canon beat title else `Untitled beat`; fic beat title else `Untitled beat`. |
| bidi controls | every user text the report reads (titles, authors, names, roles, themes, notes, verdicts, divergence, the project name, `date_text`, and the inlined timeline map) loses the explicit bidi embedding, override and isolate controls U+202A-U+202E and U+2066-U+2069 (`data.bidi_clean`), before the defaults above (a text of controls only is empty). One stray override in a title would otherwise mirror the rest of every sentence that quotes it, other fanfics' names included. Marks (U+200E, U+200F, U+061C) stay. |
| fanfic label | the name the report uses for a fanfic everywhere (graph labels and headers, table and CSV heads, `Q(fic)` in sentences, the "Not shown" note, the `s-fics` `<h3>`). Group fanfics by title (after the default above); every title is **taken** by its group. A title no other fanfic has: label = title. A group of two or more (groups in the order of their first fanfic in `ficIds`): if every fanfic in it has a non-empty author, no two authors are equal and none of the names `{title} (by {author})` is taken, label = `{title} (by {author})` and those names are taken; otherwise the first in `ficIds` order keeps the plain title and each other one, in `ficIds` order, gets `{title} ({k})` with the smallest `k >= 2` not taken, which is then taken. So labels are unique across all fanfics: a generated name never equals another fanfic's title or label (titles `X`, `X`, `X (2)` give `X`, `X (3)`, `X (2)`; `Juliet` by ann, `Juliet` by bob and `Juliet (by ann)` by zed give `Juliet`, `Juliet (2)`, `Juliet (by ann)`). The part after the title (` (by …)`, ` (k)`) is the label's **suffix** (2.4). |
| positions | `pos` as stored (finite, normalize guarantees it). Plotted positions are clamped to [0, 100] (`x`); every difference (shift, drift) uses the raw `pos`, as `score_fic` does. |
| canon beat weight | `w = WEIGHTW.get(weight) or 1` (major 2, minor 1, detail 0.5); `major = weight == 'major'`. |
| relation of a canon beat in a fanfic | `rel[e] = score['status'].get(e.id) or 'omitted'` (the strongest match wins; on a tie the earliest fic beat: `score['best'][e.id]`). |
| relation value | `v[e] = RELW[rel]` for same 1, altered 0.6, inverted 0.3; `omitted` 0. For every comparison and sort the integer forms are used, so no result depends on float rounding: `v10 = {same: 10, altered: 6, inverted: 3, omitted: 0}` and `w2 = 2 w` (major 4, minor 2, detail 1, unknown 2). |
| matched fic beat | as `score_fic`'s `is_new` is false: `al.beats[id]` exists, has `o`, `rel != 'new'` and `o` is a canon id. Everything else is a **new** beat (also a match to a canon id that no longer exists). A canon beat can have more than one matched fic beat: only the best one sets `rel` and `sim`; all of them are plotted in the timing graph and count in the timing numbers (this is what `score_fic`'s drift does). |
| beat similarity `sim` | of the best fic beat's alignment entry: a number (not bool) that is finite gives `min(1, max(0, sim))`; anything else (missing, null, NaN, text) gives `None` = "no score". Normalize turns a stored null into 0, so null reads as 0 on stored projects; that is the stored value, not a guess. |
| character entry | for each canon character (`o.an.chars`, in order) the first `al.chars` entry with `o == c.id` (as `score_fic`). No entry: state `unlisted`, label `Not listed`. Entry without `f`, or `status == 'absent'`: `absent`, label `Absent`. Otherwise present: label `CST[status][1]` (`Faithful`, `Changed`, `New`); `traitSim`/`motiveSim` as numbers (D24: null and NaN count as 0), `match = (traitSim + motiveSim) / 2`. Entries whose `o` is null or is not the id of a canon character are **new characters** when they name a fanfic character (`f` truthy) and their status is not `absent`; any other such entry (no canon character and no fanfic character, such as an absent leftover of an old analysis) is left out of the report, as normalize drops entries with neither side. |
| character names | canon `c.name`; fic name: the fic's `an.chars` entry with `id == entry.f`, its `name`; missing gives `None`. Renamed: present, fic name not None and `fic name != canon name` (exact string compare, as `exports._md_fic`). |
| themes | key = `' '.join(t.split()).casefold()`; label = the first spelling met (original's themes first, then compared fanfics in report order, each `shared`, `dropped`, `added`). Fanfics that are not compared (stale ones included) add no theme. Empty keys are skipped. |
| verdict | `scoring.verdict_for(f, score)` for compared fanfics only (a stale comparison's verdict is not shown). |

### 2.2 Report order

Every graph, table and list puts fanfics in **report order**: compared fanfics by `score['overall']` descending, ties
by their index in `p['ficIds']`; then the others in `ficIds` order. Graphs 2 to 9 show compared fanfics only; under
each such graph a note names the others (2.4). No graph needs a categorical colour per fanfic: fanfics are always rows,
columns or panels with their title written beside them, so the 8-colour fold rule never applies.

### 2.3 Colours, marks and type (all graphs)

The relation colours are the page's (`index.html` `--same`, `--alt`, `--inv`, `--om`), with one exception: the
report's light altered colour is `#c98500`, one step darker than the page's `#e89a00` in the same hue (ΔE 7.8), so
that it reaches 3:1 on white and printed orange marks need no other relief (Appendix B). Light surface `#ffffff`, dark
surface `#14161c` (the page's `--bg`). Every other value below is from the page or the method's `palette.md`;
Appendix B holds the validator runs.

| Role | CSS variable | Light | Dark | Use |
|---|---|---|---|---|
| surface | `--bg` | `#ffffff` | `#14161c` | chart background, surface gaps and rings |
| primary ink | `--ink` | `#121418` | `#eceef2` | titles, labels, figures; the fill of **new** marks (the page draws new beats in ink), of score meters (as the page's Scores tab) and of disagreement bars |
| secondary ink | `--mut` | `#5a606a` | `#a3a9b3` | axis ticks, legends, subtitles, row sub-lines, "not mentioned" dots, the "no score" dash |
| gridline | `--line` | `#e4e6ea` | `#2b2f38` | hairlines, meter tracks |
| baseline | `--rail` | `#b9bec6` | `#4a505b` | axes, the timing diagonal, "no score" outlines |
| same | `--same` | `#1f6fd1` | `#3d8ff0` | same beat; kept themes |
| altered | `--alt` | `#c98500` | `#c48a0e` | altered beat |
| inverted | `--inv` | `#d42a5b` | `#ea5a86` | inverted beat |
| inverted texture line | (none: class `k-il`) | `#7a1834` | `#7a1834` | the 135° lines over inverted fills in print and forced-colors (2.3 Texture) |
| dropped | `--om` | `#9aa0a8` | `#6b717a` | dropped: gray **hatch** (45° lines on surface) **plus a 1px outline**, never a solid fill |
| similarity / agreement bins 1-5 | `--q1` .. `--q5` | `#84b9f3`, `#519ced`, `#2370cd`, `#1757ac`, `#0e3d7e` | `#1757ac`, `#2370cd`, `#338ced`, `#6aabf1`, `#b6d5f8` | ordinal blue ramp from `palette.md` (light: steps 250, 350, 500, 600, 700; dark flips: 600, 500, 400, 300, 150) |
| traits bar | `--tr` | `#519ced` | `#1b64be` | character graph |
| motives bar | `--mo` | `#1757ac` | `#519ced` | character graph |
| label on same / altered / inverted | `--same-t`, `--alt-t`, `--inv-t` | `#ffffff`, `#ffffff`, `#ffffff` | `#ffffff`, `#ffffff`, `#ffffff` | counts printed inside a fill (APCA picks, Appendix B) |
| label on bins 1-5 | `--q1t` .. `--q5t` | `#121418`, `#ffffff`, `#ffffff`, `#ffffff`, `#ffffff` | `#ffffff`, `#ffffff`, `#ffffff`, `#121418`, `#121418` | figures printed inside a bin colour |

Validator results (Appendix B): the three relation colours pass every check in both modes, on adjacent pairs and on
all pairs (worst CVD ΔE 12.6 light / 10.7 dark, normal-vision 21.1 / 19.4; every mark at least 3:1 on its surface,
light altered 3.07:1). Gray fails the chroma floor by design (it is not a category hue) and dark gray next to dark
inverted fails CVD (3.4): so **dropped is never a solid gray fill**; it is the hatch texture plus outline everywhere,
which carries it without hue. New is ink, a neutral far from every hue (ΔE 38.0 light / 30.6 dark to same). The bin
ramps pass `--ordinal` in both modes. Traits/motives pass as a pair in both modes (normal-vision ΔE 21.4 light / 17.1
dark) and are also told apart by position (traits always the upper bar).

Same and inverted have the same lightness (contrast 1.01:1 in both modes), so in a black-and-white print, on a
grayscale screen or for a reader who sees no colour they would be the same gray. Inverted therefore always has a
second cue that is not colour: a texture on inverted fills in print and forced-colors (graphs 2, 3, 9 and their
legends), a downward triangle in graph 4 (on screen too), and a corner mark in graph 5.

Bin of a ratio `r` in [0, 1]: the bin of the rounded percentage that is printed, `b = min(4, js_round(r * 100) // 20)
+ 1` (bin 1: 0-19%, 2: 20-39%, 3: 40-59%, 4: 60-79%, 5: 80-100%; legend labels exactly `0–19%`, `20–39%`, `40–59%`,
`60–79%`, `80–100%`, with an en dash). So a cell or tooltip that says `80%` is always in the `80–100%` colour: r 0.7951
gives `80%` and bin 5, r 0.7949 `79%` and bin 4, r 0.3996 `40%` and bin 3, and r 0.795, 0.7999999999999999 and 0.8
all give `80%` and bin 5. Graphs 5 and 8 and their legends use this function.

Marks (method `marks-and-anatomy.md`): bars 10-16px thick (never over 24), square at the baseline, 4px rounded data
end; a 2px surface gap between touching segments and cells; dots r >= 4 with a 2px surface ring (the only smaller dot
is graph 7's quiet "not mentioned" mark); lines and hairlines 1px solid (never dashed); no stroke drawn around a fill
to separate it (the dropped outline is its encoding, not a separator). Text never wears a data colour, except labels
inside a fill (`--*-t`). A rounded end never has a radius above half the mark's width or height (`bar_path` uses
`r = min(r, w / 2, h / 2)`).

Type: `font-family="Overpass, Arial, Helvetica, sans-serif"` on every root (the exports' `mapsvg.FONT`; no web font, so
Arial or its metric twin renders). Only these size/weight pairs, which `textmeasure` has tables for: 12/400, 12/600,
13/400, 13/600, 15/600, 15/800. Widths: `width(s, size, wt) = tw(s, size, wt) * 1.1` (Arial measures within 8% of the Overpass table; Appendix B) and
`fit(tw, s, max_w, size, wt)`: `s` when `width(s) <= max_w`; else the longest prefix `p` that ends on a character
boundary with `tw(p + '…') <= max_w / 1.1` (binary search over the boundaries), trailing whitespace removed, then `…`;
`''` when `p` is one UTF-16 unit or less. That is `textmeasure.fit_text` (the page's fitText) except where it may cut:
a **character boundary** (`svg.cut_points`) is any place between two code points except inside a surrogate pair,
before a combining or spacing mark (category Mn, Me, Mc), before U+200D, right after U+200D, before a variation
selector (U+FE00-U+FE0F, U+E0100-U+E01EF), an emoji skin tone (U+1F3FB-U+1F3FF), a tag character (U+E0020-U+E007F)
or U+20E3, and between the two regional indicators of a flag (paired from the start of each run). So a fitted label
never shows half an emoji, half a flag or a letter without its accent (`fit_text` cuts in UTF-16 units, and the lone
half became U+FFFD in the file). For text without such characters both give the same result. Axis ticks and table figures use `font-variant-numeric: tabular-nums` (a CSS rule on
`.k-tick` and on table cells).

Hatch pattern, one per chart root, id `{cid}-h` (`cid` in 2.4):

```
<pattern id="{cid}-h" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
<rect class="k-hb" width="6" height="6" fill="#ffffff"/><line class="k-hl" x1="0" y1="0" x2="0" y2="6" stroke="#9aa0a8" stroke-width="2"/></pattern>
```

A dropped mark is `<rect class="k-om" … fill="url(#{cid}-h)" stroke="#9aa0a8" stroke-width="1"/>`, its rect inset by
0.5px on each side so the outline stays inside the cell.

Texture for inverted fills, one pattern per chart root next to the hatch, id `{cid}-i` (135°, the mirror of the
dropped hatch):

```
<pattern id="{cid}-i" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(-45)">
<line class="k-il" x1="0" y1="0" x2="0" y2="6" stroke="#7a1834" stroke-width="2"/></pattern>
```

Right after every inverted fill of graphs 2, 3 and 9 (segments, cells and the `Inverted` legend swatch) comes an
overlay with the same geometry: `<rect class="k-ti" display="none" fill="url(#{cid}-i)" …/>` (a `<path>` with the same
`d` for a segment drawn as a path). It stays hidden on screen, as the method asks (texture is the backup channel), and
shows in print and in forced-colors mode through CHART_CSS:
`@media print{.k-ti{display:inline}} @media (forced-colors:active){.k-chart{forced-color-adjust:none}.k-ti{display:inline}}`.
`#7a1834` is 2.13:1 against light inverted and 3.14:1 against dark inverted (Appendix B).

### 2.4 SVG conventions (all graphs)

Each graph function returns a list of `Chart` parts (5.3). A part is wrapped by `svg.wrap(chart, standalone)`:

```
<svg xmlns="http://www.w3.org/2000/svg" class="k-chart" width="{W}" height="{H}" viewBox="0 0 {W} {H}"
 font-family="Overpass, Arial, Helvetica, sans-serif" role="img" aria-labelledby="{cid}-t {cid}-d">
<title id="{cid}-t">{title}</title><desc id="{cid}-d">{subtitle}</desc>
[standalone only: <style>{STANDALONE_CSS}</style>]
<defs>{hatch pattern}{inverted texture pattern}</defs>
<rect class="k-bg" width="{W}" height="{H}" fill="#ffffff"/>
[standalone only: <text class="k-ink" x="16" y="26" font-size="15" font-weight="800" fill="#121418">{title}</text>
 one <text class="k-mut" x="16" y="{44 + 16 i}" font-size="12" font-weight="400" fill="#5a606a">{line i}</text> per
 subtitle line
 <g transform="translate(0,{56 + 16 (lines - 1)})">] {body} [standalone only: </g>]
</svg>
```

(one line in the output; the line breaks above are for reading). The title is fitted to `W - 32` (15/800). The subtitle
is never cut: it is wrapped at spaces into lines that each fit `W - 32` (12/400, `svg.wrap_lines`; a single word wider
than that would be fitted), 16px apart, because graphs 3 and 9 key their bold and gray rows only there and a cut can
fall inside a number (`from 0 to 10…`). Standalone `H` is the body height + 56 + 16 (lines - 1). The inline
form (`standalone=False`) adds `style="max-width:{W}px;min-width:{n(min(W, 640))}px"` to the root, after `class`, so
a narrow chart does not stretch in the page and a wide one does not shrink below 640px on a phone (the figure scrolls
sideways instead, CSS 4.2; at 640px, 12px text still renders at about 8.7px); everything else is the same.

**Width rule (every graph):** `W = max(W from the graph's own rule, ceil(legend right end) + 16)`, where the legend
right end is the second value `svg.legend()` returns (graphs without a legend: their own rule). No graph's rule may give
more than 880; the legends below all end before 864.

- `cid`: `c{NN}` for a one-part graph, `c{NN}-{part}` otherwise (`NN` the graph number, 2 digits). Unique in the
  report, so ids and the hatch reference never clash between inline SVGs.
- Every element that has a colour carries a class **and** the light value as a presentation attribute
  (`class="k-same" fill="#1f6fd1"`), so a viewer without CSS shows the light version; the CSS rules (light, dark,
  print) override the attribute. Class names, all prefixed `k-`: `k-bg k-ink k-mut k-grid k-base k-same k-alt k-inv
  k-new k-om k-hb k-hl k-il k-ti k-q1..k-q5 k-q1t..k-q5t k-same-t k-alt-t k-inv-t k-tr k-mo k-trk k-nos k-ring
  k-halo k-tick k-dl k-m k-chart`. Fill classes set `fill` to their variable (`k-ink` `--ink`, `k-new` `--ink`,
  `k-same` `--same`, `k-q3t` `--q3t` …); `k-grid` (`--line`), `k-base` (`--rail`), `k-hl` (`--om`) and `k-il`
  (`#7a1834` in both modes) set `stroke`; `k-hb` fill `--bg`; `k-om` sets `stroke: var(--om)` only (its fill stays
  the pattern); `k-ti` sets no colour (its fill is the `url(#{cid}-i)` pattern; only `display` in print and
  forced-colors, 2.3); `k-nos` (no score) sets `fill: var(--bg); stroke: var(--rail)`; `k-trk` fill `--line`;
  `k-ring` stroke `--bg`;
  `k-halo` sets `stroke: var(--bg); stroke-width: 4px; paint-order: stroke; stroke-linejoin: round` (text over marks;
  its presentation attributes `stroke="#ffffff" stroke-width="4" paint-order="stroke" stroke-linejoin="round"`);
  `k-tick` sets `font-variant-numeric: tabular-nums`; `k-dl` marks direct labels (no style; the render check uses it);
  `k-m` is the tooltip group. `svg.LIGHT` maps each colour class to `{property: light value}`; a test checks every
  coloured element against it. Each element carries at most one class that sets `fill` and at most one that sets
  `stroke` (for example `k-same k-ring`, `k-ink k-halo`), so no two rules fight over one property.
- Tooltips: every data mark is wrapped in `<g class="k-m"><title>{text}</title>…</g>`; the text is given per graph.
  This works without JavaScript (browsers show `<title>` on hover). CSS `.k-m:hover>:not(title){opacity:.8}` lifts the
  hovered mark. Marks smaller than 24px in either direction get, as the first child after the title, an invisible
  hit area at least 24px across (the method's minimum, gap included): a `<rect … fill="#000" fill-opacity="0"/>`
  padded to at least 24x24 around the mark, or a circle r 12. A hit area never holds another mark's centre, or a
  later one would steal the pointer and show the wrong tooltip: grid cells use their own cell (the mark plus its share
  of the gaps) as the area, and graph 4's scattered marks use nearest-mark areas (`svg.hit_polygons`): the octagon
  around the centre with corners at `12 / cos(22.5°)` (so at least 24px across), cut down to the points nearer to
  this centre than to any other mark's of the same panel (each half-plane `(p - mid)·(other - centre) <= 0`), as
  `<path d="M{x},{y}l{dx},{dy} …z" fill="#000" fill-opacity="0"/>` (coordinates to 0.1px, the first corner absolute,
  then relative steps); a mark with no other centre within `2 · 12 / cos(22.5°)` keeps the plain circle r 12; of two
  marks at the same centre the later drawn keeps the spot and the earlier gets no area. Tooltips enhance only: every value is also in the table
  under the graph. A tooltip text that ends with a user text (a note) gets the final `.` only when that text does not
  already end in `.`, `!` or `?`.
- Numbers in attributes: `svg.n(x)`: `r = round(x, 2)`; `'0'` when `r == 0`; `str(int(r))` when `r` is integral, else
  `repr(r)`. Never `NaN` or `inf` (a test parses every number).
- Text content and `<title>` go through `svg.text(s)`: XML-invalid characters (U+0000-U+0008, U+000B, U+000C,
  U+000E-U+001F, U+FFFE, U+FFFF) become U+FFFD, then `jscompat.esc`. The final file text goes through
  `jscompat.lone_to_fffd`.
- Text that could be too long is fitted (`fit`, 2.3) to the space stated per graph; nothing is clipped. Order: fit the
  raw text (after the character cleaning), then escape it (as mapsvg's `esc(trunc(…))`), so an entity never counts as
  several characters and is never cut in half.
- Fanfic labels are fitted keeping their suffix (2.1), so fanfics with equal titles stay apart (`svg.fit_label`):
  a label that does not fit and has a suffix becomes `fit(title, max_w - width(suffix)) + suffix` (`Romeo and Juli…
  (by bob)`, `Verona After Dark, a V… (2)`), unless not even one letter and the `…` fit beside the suffix, when the
  whole label is fitted. Then, within one chart part and one kind of label (row labels, column headers, panel titles;
  `svg.fit_labels`), two different fanfics never show the same text: each fanfic whose fitted text equals another's
  gets its 1-based place in the graph's list (graph 1: all fanfics in report order; graphs 2-9: compared fanfics in
  report order, as the tables) and `. ` in front, `{k}. ` + its label fitted into what is left.
- Legend (graphs that need one): a row at the top of the body, `y = 0..24`, first `x = 16`. A swatch item: the swatch
  at `(x, 6)` (12x12 rect rx 2 in the item's fill; dropped: the hatch rect with outline; inverted in graphs 2, 3, 9:
  the fill plus its texture overlay; other shapes as stated per graph, centred at `(x + 6, 12)`) and its label at
  `(x + 18, 16)`, 12/400 `k-mut`; the item ends at `x + 18 + width(label)`. A text item (no swatch): the text at
  `(x, 16)`, 12/400 `k-mut`, ending at `x + width(text)`. The next item starts at the previous end + 16. `svg.legend`
  returns `(markup, right end)`, the right end being the last item's end.
- Rotated column headers (graphs 3, 7, 8, 9): band of 124px; for a column centred at `cx` and band bottom `hb`:
  `<text class="k-ink" font-size="12" font-weight="600" transform="translate({cx + 4},{hb - 6}) rotate(-45)">` with the
  title fitted to 150px. Charts with rotated headers keep 104px right of the last column for them.
- Fanfic column width `cw` (graphs 3, 7, 9): 28 for up to 12 columns, 22 for 13-16, 20 for 17-20 (rotated
  baselines 14.1px apart, more than a 12px bold line). More than 20 compared fanfics: the graph is split into column
  groups of 20 (parts), in report order.
- "Not shown" note: when at least one fanfic is compared and at least one is not, graphs 2-9 are followed (in HTML, a
  `<p class="fnote">` inside the figure; not in the SVG) by exactly
  `Not shown: “{fanfic label}” ({state label lower-cased}), “{fanfic label}” ({state label lower-cased})….`, e.g.
  `Not shown: “Draft” (not compared yet), “Old one” (needs comparing again).`
- Empty states: a graph with nothing to draw returns `[]`; the HTML shows `<p class="empty">{message}</p>` in place of
  the figure and its table (2.15); the ZIP leaves out its SVG but keeps its CSV (header only, with the same head as a
  full one: one column per compared fanfic whenever fanfics are compared, as in E2, E4, E5 and E6), so a spreadsheet
  reads every export of a project by the same column layout.
- Parts and print height: every part's body height `H` is at most 960 (so it fits one A4 page at the print scale,
  4.2). The per-graph limits that keep it so are in each graph's "Parts" line and in 7. Row parts of fanfics get the
  part title suffix ` (fanfics {a}–{b} of {k})` (k = the fanfics the graph shows: `t` for graph 1, `n` otherwise).
- Fanfic names in graphs, tooltips and table heads are the **fanfic label** (2.1); `{fic}` below means the label. In
  graphs it is fitted by the rule above ("fitted to N" for a fanfic label means `fit_labels` to N).

### 2.5 Graph 1: Scores (`01-scores`)

Question: how close is each fanfic to the original, overall and on each part of the score?

Form: meter list (method: "several ratios, one per named row, each against its own limit"), six panels sharing the
rows. Every meter has the same 60px track, so one 0-100% unit has one length across the row. Ink fill on the gridline
track, as the page's Scores tab draws meters (`--line` is the lighter neutral step under ink: 14.8:1 light, 11.5:1
dark); no relation colour is used, since blue means "same beat" in the other graphs. One series, no legend; the panel
headers name the measures. Similarity stands out by its first position and its larger figure.

Data, per fanfic in report order (all fanfics, compared or not):

| Panel header (exact) | Value | Panel x |
|---|---|---|
| `Similarity` | `overall` | 212 |
| `Beats kept` | `retention` | 320 |
| `Order` | `order` | 428 |
| `Motives` | `motives` | 536 |
| `Characters` | `chars` | 644 |
| `From canon` | `1 - invention` | 752 |

Geometry: W 880. Header texts 12/600 `k-mut` at `(panel x, 16)` (the last, `From canon`, ends at 823). Row `i` top
`y = 28 + 36 i`, centre `cy = y + 18`; hairline `k-grid` from x 16 to 864 at `y` for `i > 0`. Row label: fanfic label
13/600 `k-ink` at `(16, cy - 2)` fitted to 184; sub-line 12/400 `k-mut` at `(16, cy + 13)` fitted to 184:
`by {author}` when the author is set, else nothing. Meter: track `rect(panel x, cy - 5, 60, 10)` rx 5 `k-trk`; fill
`rect(panel x, cy - 5, max(2, 60 v), 10)` rx 5 `k-ink` when `v > 0`; figure `pct(v)` start-anchored at
`(panel x + 64, cy + 4)`, 4px after its own track, 13/600 for Similarity, 12/600 for the others, class `k-ink k-tick`
(tabular figures, so the figures of a panel line up). The widest, Similarity `100%`, ends by panel x + 100.5, at least
7.5px before the next panel's track, so every figure sits nearer its own meter than the next one (a figure
right-aligned at panel x + 100 ended 8px before the next track and 12-21px after its own, and read as the next
meter's); the last figure ends by 850. Not compared: instead of meters, the state label 13/400 `k-mut` at
`(212, cy + 4)`.
Parts: at most 24 rows per part (suffix ` (fanfics {a}–{b} of {t})`). `H = 28 + 36 rows + 8` (at most 900).

Tooltip per meter: `{fic}: {measure name} {pct}` where measure names are exactly `similarity`, `beats kept`,
`order kept`, `motives match`, `characters match`, `beats from the canon`.

Table / CSV (`table_scores`): `Fanfic`, `Author`, `State`, `Similarity`, `Beats kept`, `Order`, `Motives`,
`Characters`, `From canon` (ratios), `Timing shift` (`drift`, points), `Major beats kept` (`{majK} of {majT}`),
`First departure` (`{num}. {title} ({REL[divRel]['label'].lower()})`, e.g. `21. Romeo's suicide (inverted)`;
`none` when `div` is None). Not compared rows: only `Fanfic`, `Author`, `State`.

Empty: no fanfics at all: E0.

```
                     Similarity  Beats kept  Order       Motives     Characters  From canon
Wake Before Dawn     █████░ 76%  ████░░ 67%  ██████ 99%  ████░░ 71%  ████░░ 72%  ██████ 94%
by lark_and_nightin…
The Nurse's Tale     ████░░ 72%  ████░░ 67%  ██████ 99%  ████░░ 63%  ████░░ 62%  █████░ 88%
Draft two            Not compared yet
```

### 2.6 Graph 2: Beat fates (`02-beat-fates`)

Question: what does each fanfic do with the original's beats, and how many does it add?

Form: stacked horizontal bar chart (method: "compare several wholes on one shared axis"); every whole is the same
canon (N beats), so the bars are equal length and the split is read from the segments. New beats are not part of the
canon, so they get their own bar panel on the right; both panels count beats, so both use **one scale** `s` (px per
beat): a new beat is drawn exactly as long as a canon beat, and lengths along a row compare honestly.

Data per compared fanfic: `counts.same`, `counts.altered`, `counts.inverted`, `counts.omitted` (sum = N =
`score['total']`) and `counts.new`.

Geometry: W 880. Legend (y 0..24): `Same beat` (same), `Altered` (alt), `Inverted` (inv, with its texture overlay),
`Dropped` (hatch), `New in fic` (a 12x12 rx 2 rect `k-new`, as the bars it names). Row `i` top `y = 52 + 36 i`, bar
`y + 10 .. y + 26` (16px). Row label as graph 1 (fanfic label only, at `cy + 4`).

- Scale: `R = max(1, max new)` over every compared fanfic (so every part has the same scale);
  `s = min(452 / N, 572 / (N + R), 444 / R)`. Left panel `x(c) = 212 + s c`, width `N s` (at most 452). Right panel start `xr = 212 + max(N s, 128) + 40`. So the right
  panel ends at most at 824 and its value label (at most 4 digits) at 862.
- Panel headers 12/600 `k-mut` at y 44: `Canon beats ({N})` at x 212 (at most 121px wide, so it ends before `xr`),
  `New beats` at `xr`.
- Left panel segments in the order same, altered, inverted, dropped, zero counts skipped; segment k spans `x(start)`
  to `x(start + count)` minus 2px for the surface gap, except the last drawn segment (no gap); width
  `max(1, x(start + count) - x(start) - gap)`; the first segment is square at its left, the last has a 4px rounded
  right end (a path, radius clamped as 2.3). Label: the count, 12/600, centred, only if
  `segment width >= width(str(count), 12, 600) + 8`; class `k-same-t`, `k-alt-t`, `k-inv-t`, and for dropped
  `k-ink k-halo`.
- Right panel: bar `bar_path(xr, y + 10, new s, 16, 4)` `k-new`; value 12/600 `k-ink` at `(bar end + 6, y + 22)`;
  zero new: no bar, `0` at `(xr + 6, y + 22)`.
- Ticks (both panels, steps from the list 1, 2, 5, 10, 20, 50, 100, … = 1, 2, 5 × 10^k, which never runs out): left
  `step` = the first with `N / step <= 6` and `step s >= 28`, ticks `0, step, … <= N` at `x(t)`; right `step_r` = the
  first with `R / step_r <= 4` and `step_r s >= 28`, ticks `0, step_r, … <= R` at `xr + s t`. Vertical `k-grid`
  hairlines at each tick from `y = 52` to the last row's bottom, drawn first; labels 12/400 `k-mut k-tick`, centred, at
  `y = last row bottom + 14`. Example: `s = 18.83`, left ticks 0, 5, … 20, right panel 37.7px wide with ticks 0 and 2.

Parts: at most 24 rows per part (suffix ` (fanfics {a}–{b} of {n})`). `H = 52 + 36 rows + 24` (at most 940).

Tooltips: segment `{fic}: {count} of {plural(N, 'canon beat')} {phrase} ({pct(count / N)})` (`1 of 1 canon beat kept
the same (100%)` for a one-beat original), phrase `kept the same`,
`altered`, `inverted`, `dropped`; new bar (or the `0` text) `{fic}: {plural(new, 'new beat')} ({pct(invention)} of
its {plural(nf, 'beat')})`, the parenthesis left out when `nf == 0`.

Table / CSV (`table_fates`): `Fanfic`, `Same`, `Altered`, `Inverted`, `Dropped`, `New`, `Canon beats`, `Fanfic beats`.

Empty: E0, E1, E2 (2.15).

```
[■ Same beat] [■ Altered] [■ Inverted] [▨ Dropped] [■ New in fic]
                     Canon beats (24)                                      New beats
Wake Before Dawn     ██████ 11 ██████ ██3 █2 ▨▨▨▨▨ 8 ▨▨▨▨▨                 █ 1
The Nurse's Tale     █████ 10 █████ ███ 5 ███ ▨▨▨▨▨▨ 9 ▨▨▨▨▨▨              ██ 2
Rival Roasters       ██ 5 ██ ████ 7 ████ █2 ▨▨▨▨▨▨▨ 10 ▨▨▨▨▨▨▨              █ 1
                     0    5    10    15    20                              0  2
```

### 2.7 Graph 3: Canon coverage (`03-canon-coverage`)

Question: which canon beats does each fanfic keep, change or drop?

Form: a categorical grid (rows = canon beats in canon order, columns = compared fanfics in report order); colour =
relation, dropped = hatch. A heatmap-style grid is the form for "a grid" of classes; there are 4 classes, well under
the 7-class limit.

Geometry: legend (y 0..24): `Same beat`, `Altered`, `Inverted` (with its texture overlay), `Dropped` (the legend ends
at 344; what bold and gray rows mean is in the subtitle). Header band y 28..152 (`hb = 152`): one rotated header per
fanfic column, then one more rotated header `Kept by`. Columns start at `x0 = 280`, column `j` centre
`cx = 280 + cw j + cw / 2`. Row `r` top `y = 156 + 22 r`:

- number `{num}` 12/600 `k-mut`, right-aligned at x 40, y `y + 15`;
- title at x 48, y `y + 15`, fitted to 224: 13/600 `k-ink` for major beats, 13/400 `k-ink` for minor, 13/400
  `k-mut` for small details; major rows also get a marker `rect(4, y + 5, 3, 12)` rx 1.5 `k-ink`;
- cell `rect(x0 + cw j + 1, y + 2, cw - 2, 18)` rx 3: `k-same` / `k-alt` / `k-inv` (inverted followed by its
  texture overlay, 2.3), or the dropped mark;
- kept-by text `{k} of {n}` 12/400 `k-mut` at `x0 + cw n + 8`, y `y + 15`, where `k` = compared fanfics that keep the
  beat (same or altered) and `n` = compared fanfics in this column group.

Parts: at most 36 canon beats per part (legend and headers repeated); with more than 20 compared fanfics, column
groups of 20; parts run group by group, rows within. Part titles: `Canon beat by beat` plus, when split, ` (beats
{a}–{b} of {N})` and/or ` (fanfics {a}–{b} of {n})`. `W = max(480, 280 + cw n + 104)` (`n` = columns in the part),
then the width rule of 2.4 (for the example: 480); `H = 156 + 22 rows + 8` (at most 956).

Tooltip per cell: `Beat {num}, {title}: “{fic}” {phrase}` with phrase `keeps it the same`, `alters it`,
`turns it around`, `drops it`; for a matched beat (same, altered or inverted) add ` (as “{fic beat title}”,
{pct(sim)} similar)` or ` (as “{fic beat title}”, no similarity score)`; for a dropped beat with an `al.omitted` note
add `: {note}`.

Table / CSV (`table_coverage`): `#`, `Canon beat`, `Weight` (`major`/`minor`/`detail`), `Position` (pos), one column
per compared fanfic (header = its label; cell = `REL[rel]['label']`: `Same beat`, `Altered`, `Inverted`, `Dropped`),
`Kept by` (int, over all compared fanfics).

Empty: E0, E1, E2.

```
[■ Same beat] [■ Altered] [■ Inverted] [▨ Dropped]
                                        Wake/  Nurse/ Rival/ Kept by/      (headers rotated 45°)
  1  Street brawl                      [■]    [▨]    [■]    2 of 3
  2  Romeo pines for Rosaline          [▨]    [▨]    [■]    1 of 3
▌ 4  Meeting at the feast              [■]    [■]    [■]    3 of 3
▌21  Romeo's suicide                   [■i]   [■]    [■i]   1 of 3        (■i = inverted colour)
```

### 2.8 Graph 4: Timing and order (`04-timing`)

Question: where do the canon's beats land in each fanfic: earlier, later, out of order; and where are the additions?

Form: small multiples of a position plot, one square panel per compared fanfic: x = position of the matched canon
beat in the original, y = position of the fic beat in the fanfic. A beat told at the same point lies on the diagonal;
timing drift is the vertical distance from it; reordering shows as a dot that breaks the rising order. All-pairs
colour rule: three relation colours, which pass `--pairs all` (Appendix B). New beats (no canon x) sit in a strip at
the right; dropped canon beats (no fanfic y) in a strip at the top.

Data per compared fanfic: every matched fic beat `(x = canon pos clamped, y = fic pos clamped, rel = its own
al.beats rel, major = the fic beat's weight is major)`; every new fic beat `(y)`; every dropped canon beat `(x)`.
Out-of-order beats and the biggest shift as in 2.16.

Geometry: W 880. Legend (y 0..24): `Same beat`, `Altered` (circles r 4), `Inverted` (the downward triangle below,
minor size), `New in fic` (diamond half-size 6), `Dropped` (hatch square), then the text item `Bigger dots are major
beats` (the legend ends at 614), then, when the part has at least one direct label, the text item `Numbers are canon
beats` (the key to the direct labels below, worded like the timeline map's `Numbers = canon beat`; the legend then ends
at 781). Panels, 3 per row: panel `k` (0-based within the part) at `px = 8 + 288 (k mod 3)`,
`py = 32 + 296 floor(k / 3)`. Plot: a 198px square, `X(p) = px + 58 + 1.98 p`, `Y(p) = py + 256 - 1.98 p` (x from
`px + 58` to `px + 256`, y from `py + 58` (100%) to `py + 256` (0%)). Drawn in this order:

- title (fanfic label) 13/600 `k-ink` at `(px + 8, py + 14)`, fitted to 272 (the panel titles of a part are one kind of
  label, 2.4);
- when the fanfic has at least one matched beat, a sub-line 12/400 `k-mut` at `(px + 8, py + 30)`, fitted to 272:
  `On average {points(drift)} off · {plural(moved, 'beat')} out of order` (example, Wake Before Dawn: `On average 20
  points off · 1 beat out of order`); with exactly one matched beat, `{points(drift)} off · 0 beats out of order` (no
  average of one);
- dropped strip: `Dropped` 12/400 `k-mut` right-aligned at `(px + 52, py + 46)` (it spans `px + 1` to `px + 52`, so it
  stays inside the first panel); per dropped canon beat a 6x6 dropped mark with its top left at `(x, y) = (X(pos) - 3,
  py + 39)`: `<path class="k-om" d="M{x + 0.5},{y + 0.5}h5v5h-5zm0,5l5-5" fill="none" stroke="#9aa0a8"
  stroke-width="1"/>` (`svg.dropped_mini`), the 1px outline and one hatch line from its lower left to its upper right
  corner (the hatch's direction). The 6px hatch pattern is fixed to user space, so in a 4x4 interior it shows a
  different piece at each x, often none, and the marks read as empty boxes; the drawn line is the same in every mark;
- hairlines `k-grid` at 0, 50, 100 both ways; ticks 12/400 `k-mut k-tick`: y labels `0`, `50`, `100` right-aligned at
  `(px + 52, Y(t) + 4)`; x labels at y `py + 272`: `0` and `50` centred at `X(t)`, `100` right-aligned at `X(100)`
  (`text-anchor="end"`, so it ends at `px + 256`, 5px before `New`);
- diagonal `line X(0),Y(0) → X(100),Y(100)` `k-base` 1px; in the first panel of each part only, the text
  `same timing` 12/400 `k-mut k-halo` at `(X(sx), Y(sy))` rotated -45 about that point, drawn before every dot so the
  dots stay on top. The spot `(sx, sy)` is the first of this list that no mark covers (`charts.SAME_TIMING_SPOTS`):
  8 points above the diagonal at x 62, 30, 14, 46 (`(62, 70)`, …), then 12 below it at y 60, 28, 12, 44 (`(72, 60)`,
  …), then 14 above, 18 below, 20 above and 24 below, each where the label (26 points along each axis) stays in the
  plot. Covered means the label's box (its measured width by `[-11, 5]` around the baseline, 2px margin, rotated with
  it) overlaps by more than 0.5px the box of a matched or new mark of the panel (its 2px ring included) or of a direct
  label. When every spot is covered the label is left out: the subtitle already says what the diagonal is, and a
  label half under dots (`s●ne timing`) is worse than none. The example keeps `(62, 70)`;
- new strip: hairline `k-grid` at x `px + 274` from `Y(100)` to `Y(0)`, label `New` 12/400 `k-mut` centred at
  `(px + 274, py + 272)` (it spans `px + 261` to `px + 287`; the third panel ends at 871); a diamond (path, half-size
  5; 6.5 for major) at `(px + 274, Y(pos))`, `class="k-new k-ring" fill="#121418" stroke="#ffffff"
  stroke-width="2"` (the 2px surface ring);
- matched marks: same and altered are circles r 4 (5.5 for major), `class="k-same k-ring"` (or `k-alt k-ring`) with
  `fill` the relation's light colour, `stroke="#ffffff"` and `stroke-width="2"`: the 2px surface ring (`.k-ring` sets
  `stroke: var(--bg)`). Inverted beats are downward triangles, a path through `(cx - 5, cy - 4)`, `(cx + 5, cy - 4)`,
  `(cx, cy + 5)` (coordinates from the centre scaled 1.3 for major), `class="k-inv k-ring"` with the same ring
  attributes: a shape cue, so inverted never depends on colour alone (2.3). Draw order: sorted by (`is_best`, `major`,
  canon number) ascending, so best and major marks are drawn last, on top;
- hit areas: every mark of the panel (dropped strip marks, new diamonds, matched marks, in drawing order) gets the
  nearest-mark area of 2.4, so pointing at a visible mark never shows a neighbour's tooltip;
- direct labels (`k-dl`, 12/600 `k-ink k-halo`), at most two per panel: the canon number of the biggest-shift beat
  when `|shift| >= 10`, and of the top out-of-order beat when it is a different fic beat; placed at `(cx + 8, cy + 4)`
  (`text-anchor="start"`), or `(cx - 8, cy + 4)` with `text-anchor="end"` when `cx > px + 230`. If the two labels'
  boxes intersect (boxes as in test (f2), 8.1), the out-of-order label is left out (the table still has it);
- a panel with no matched and no new beat shows `No beats to place` 12/400 `k-mut` centred at `(X(50), Y(50) + 4)`.

Below the last panel row: `Across: position in the original. Up: position in the fanfic. Both in % of the story.`
12/400 `k-mut` at `(16, H - 8)`. Parts: 9 panels each (suffix ` (fanfics {a}–{b} of {n})`).
`H = 32 + 296 panel rows + 24` (at most 944).

Tooltips: dot `“{fic beat title}” at {fpos}% matches beat {num}, “{canon title}”, at {cpos}% ({REL label}; {shift})`
with shift `{points(|fpos - cpos|)} earlier`, `{points(…)} later` or `same point` (raw positions, `same point` when
`js_round(|fpos - cpos|) == 0`); diamond `“{title}” at {pos}%: new in this fanfic`; dropped mark `Beat {num},
“{title}”, at {pos}%: dropped`. Positions written `pts(pos)` (3.1).

Table / CSV (`table_timing`): `Fanfic`, `Fanfic beat`, `Position in fanfic`, `Canon beat` (`{num}. {title}` or empty),
`Position in original`, `Shift` (points, signed, `fpos - cpos`; empty for new), `Relation` (`REL` label, `New in fic`
for new), `Out of order` (`yes` or empty). Rows: fanfics in report order, fic beats in the fanfic's event order.

Empty: E0, E1, E2.

```
[● Same beat] [● Altered] [▼ Inverted] [◆ New in fic] [▨ Dropped]  Bigger dots are major beats
 Wake Before Dawn              The Nurse's Tale              Rival Roasters
 On average 20 points off ·    On average 5 points off ·     ...
 Dropped ▨ ▨  ▨ ▨  ▨      ▨▨   Dropped ▨▨   ▨  ▨   ▨  ▨      ...
 100┼──────────────────┐ │     100┼──────────────────┐ │
    │             ●  ╱ │ ◆        │              ●●╱ │ ◆
  50┼        ▼20 ╱     │ │      50┼        ●●╱       │ │
    │  ●●●●●● ╱17      │ │        │    ●●╱           │ │
   0┼──╱───────────────┘ │       0┼●╱────────────────┘ ◆
    0        50       100 New     0        50       100 New
 Across: position in the original. Up: position in the fanfic. Both in % of the story.
```

### 2.9 Graph 5: Closeness of matched beats (`05-closeness`)

Question: along the original, where does each fanfic retell a beat closely and where only loosely?

Form: heatmap strips (method: "compare magnitude in a grid: heatmap, sequential, one hue"): rows = compared fanfics,
columns = canon beats in canon order, colour = the bin of `sim` (2.3) for every matched beat (same, altered or
inverted). An inverted beat keeps its bin colour and gets a corner mark, so graph 5 never shows a turned-around beat
as if it were simply kept (graph 3 shows the same beat as `Inverted`). Dropped = hatch; matched with no score = an
outlined empty cell with a dash.

Geometry: W 880. Legend (y 0..24): the five bins (swatches `k-q1`..`k-q5`, labels `0–19%` .. `80–100%`), `Turned
around` (a `k-q3` swatch with the corner mark, class `k-q3t`), `Dropped` (hatch), `No score` (outlined rect `k-nos`
with the dash), then the text item `Ticks mark major beats` (the legend ends at 861). Columns: `x0 = 212`,
`cw = min(24, 600 / nb)` (nb = canon beats in this part, at most 50, so `cw >= 12`); gap `g = 2`, rx 2.

- Header y 28..52: canon numbers 12/400 `k-mut k-tick` centred at `(cx, 44)`. With
  `wmax = width(str(last canon number in the part), 12, 400) + 4`: every column when `cw >= wmax`, every 5th beat
  number (5, 10, …) when `5 cw >= wmax`, otherwise every 10th; the first column always. A major tick
  `rect(cx - 1, 48, 2, 6)` `k-ink` above each major beat's column. Header `Mean` 12/600 `k-mut` at
  `(x0 + cw nb + 8, 44)`.
- Row `i` top `y = 56 + 24 i`: fanfic label 13/600 `k-ink` at `(16, y + 16)` fitted to 188; cell
  `rect(x0 + cw c + 1, y + 2, cw - 2, 20)` rx 2: class `k-q{b}` for a matched beat with a score; the dropped mark for
  a dropped beat; `k-nos` (outline) plus a centred dash `rect(cx - 3, y + 11.25, 6, 1.5)` `k-mut` for a matched beat
  with no score (the dash matches the `—` of a missing Mean, so it is not confused with a dropped cell). An inverted
  cell with a score also gets the corner mark, a path `M{x2 - 7},{y1} H{x2 - 2} A2,2 0 0 1 {x2},{y1 + 2} V{y1 + 7} Z`
  (`x2` = cell right, `y1` = cell top, so it follows the rounded corner), class `k-q{b}t` with that class's light
  value as `fill`; an inverted cell with no score gets the same corner in `k-mut`.
- Mean figure `pct(mean)` (or `—` when None) 12/600 `k-ink` at `(x0 + cw nb + 8, y + 16)`, where mean = the mean of
  the non-None sims of the fanfic's matched canon beats (same, altered or inverted) over the whole canon (not per
  part).

Parts: canon beats in parts of 50 in canon order (the last part holds the rest; titles ` (beats {a}–{b} of {N})`);
at most 36 rows per part (` (fanfics {a}–{b} of {n})`); parts run row group by row group, beats within.
`H = 56 + 24 rows + 8` (at most 928).

Tooltip per cell: `“{fic}”, beat {num} “{title}”: {pct(sim)} similar ({REL label})`, `… : no similarity score
({REL label})`, or `… : dropped`.

Table / CSV (`table_closeness`): `#`, `Canon beat`, `Weight`, one column per compared fanfic: the ratio, or the text
`dropped`, or `no score`; last row `#` empty, `Canon beat` = `Mean`, the means (empty when None).

Empty: E0, E1, E2.

```
[■0–19%][■20–39%][■40–59%][■60–79%][■80–100%][◩ Turned around][▨ Dropped][□ No score]  Ticks mark major beats
                      1    ▴5   ▴   10  ▴  ▴15  ▴   20  ▴   ▴    Mean
Wake Before Dawn      █ ▨ ▨ █ ▨ █ ▨ █ ▨ █ █ █ ▨ █ ▨ █ █ ▓ ▓ ◩ ◩ ▨ ▒ ▓   79%
The Nurse's Tale      ▨ ▨ ▓ █ ▨ ▒ █ █ ▨ ▨ ▒ █ █ █ ▓ ▒ █ ▨ ▨ ▨ █ █ ▨ █   76%
```

### 2.10 Graph 6: Characters (`06-characters`)

Question: which characters survive, change, vanish or arrive in each fanfic; how well do traits and motives hold?

Form: a grid of small meter pairs: rows = canon characters (canon order) plus a last row for new characters, columns =
compared fanfics. Each present cell holds two thin bars (traits above, motives below; "1 hue, 2 shades", told apart by
position and the legend) with their figures, and the status word. Two measures per cell on one 0-100% scale.

Geometry: legend (y 0..24): `Traits match` (`k-tr`), `Motives match` (`k-mo`), `Absent` (hatch). Header y 28..48: fanfic
label 12/600 `k-ink` at `(cx0 + 4, 44)` fitted to 108, `cx0 = 176 + 116 j`. Row `r` top `y = 52 + 48 r`, hairline
`k-grid` at `y` from 16 to `W - 8` for `r > 0`. Row label: canon name 13/600 `k-ink` at `(16, y + 20)` fitted to 152,
role 12/400 `k-mut` at `(16, y + 36)` fitted to 152. The new-characters row label is `New characters` (13/600) with
no role. Cell contents:

- line 1 at `(cx0 + 4, y + 15)`: the status label 12/600 (`k-ink` for present, `k-mut` for `Absent`/`Not listed`);
  renamed present characters add ` · as {fic name}` 12/400 `k-mut`, the whole line fitted to 108 (status first, the
  rest fitted into what is left);
- present: traits track `rect(cx0 + 4, y + 22, 64, 6)` rx 3 `k-trk`, fill width `64 traitSim` (min 2 when > 0) `k-tr`;
  figure `pct(traitSim)` 12/400 `k-ink`, end-anchored at `(cx0 + 108, y + 28)`; motives the same at `y + 33`
  (`k-mo`), figure at `y + 39`;
- absent: a dropped mark `rect(cx0 + 4, y + 24, 64, 12)`;
- not listed: line 1 only;
- new-characters row: line 1 `{k} new` (12/600 `k-ink`) or `None` (12/600 `k-mut`); line 2 at `(cx0 + 4, y + 32)`
  the names joined `, ` (unnamed ones as `unnamed`), 12/400 `k-mut`, fitted to 108.

Parts: at most 6 fanfic columns per group and 14 canon characters per part (the new-characters row goes in the last
part of each group). Part title suffix ` (fanfics {a}–{b} of {n}, characters {c}–{d} of {m})`, each half present
only when that direction is split (`m` = canon characters). `W = max(480, 176 + 116 cols + 8)`;
`H = 52 + 48 rows + 8` (at most 780).

Tooltip per cell: `{canon name} in “{fic}”: {status label}` + (renamed: `, as {fic name}`) + (present: `. Traits
{pct}, motives {pct}`) + (`. Kept: {kept joined ', '}` if any) + (`. Lost: …` if any) + (`. Added: …` if any) +
(`. {note}` if the entry has a note) + `.` (left out when the text already ends in `.`, `!` or `?`, 2.4); new row:
`New in “{fic}”: {names joined ', '}`.

Table / CSV (`table_characters`): `Fanfic`, `Canon character` (`(new)` for new), `Role`, `In the fanfic` (fic name),
`Status`, `Traits match`, `Motives match` (ratios, present only), `Traits kept`, `Traits lost`, `Traits added`
(joined `, `), `Note`. Rows: fanfics in report order; per fanfic its canon characters in canon order, then its new
characters in `al.chars` order.

Empty: E0, E1, E3.

```
[■ Traits match] [■ Motives match] [▨ Absent]
                  Wake Before Dawn   The Nurse's Tale   Rival Roasters
Romeo             Changed            Faithful           Changed
protagonist       ████░░  72%        ████░░  70%        ███░░░  60%
                  █████░  80%        █████░  85%        ████░░  75%
Friar Laurence    Faithful           Faithful           Changed · as Larry
mentor            █████░  85%  …
The Nurse         Absent             Changed            Changed · as Nell
supporting        ▨▨▨▨▨▨             …
New characters    1 new              2 new              1 new
                  Balthasar          Lady Capulet, Su…  Rosie
```

### 2.11 Graph 7: Themes (`07-themes`)

Question: which themes stay, go or arrive, across the fanfics?

Form: categorical grid like graph 3: rows = themes, columns = compared fanfics; symbol per cell (shape and colour both
differ: kept = blue square, dropped = hatched square, added = ink diamond, not mentioned = small gray dot).

Rows: group `From the original`: the original's themes in `o.an.themes` order (by key), then every other key that a
compared fanfic lists as `shared` or `dropped` (first-seen order: compared fanfics in report order, each `shared`,
`dropped`), because the comparison then says the original has it (an LLM comparison stores its own wording and is not
shown the original's list, so the themes it keeps or drops need not be on that list). Then group `Added by fanfics`:
the keys that only `added` lists name (first-seen order). Cell of compared fanfic F for key t, in either group:
`kept` if t is in F's `shared` keys, else `dropped` if in `dropped`, else `added` if in `added`, else `unlisted`. So
F13 (the stored lists) and graph 7 say the same for every theme and fanfic, every `Added by fanfics` row has at least
one `added` cell and no `kept` or `dropped` one, and the counts `{k} of {n} keep` / `{k} of {n} add` and the subtitle
stay true.

A group with no rows is left out.

Geometry: legend (y 0..24): `Kept` (`k-same` square), `Dropped` (hatch), `Added` (diamond `k-new`), `Not mentioned`
(circle r 1.5 `k-mut`). Header band y 28..152, rotated fanfic headers, then one more rotated header `How many`. The count
column (12/400 `k-mut` at `x0 + cw n + 8`) shows `{k} of {n} keep` on a theme row of the original group (k = compared
fanfics in the column group that keep it) and `{k} of {n} add` on a row of the other group (k = compared fanfics in
the column group whose cell is `added`). Rows of 22px from y 156; a group row: label 12/600 `k-mut` at `(16, y + 15)`
and a hairline `k-grid` at `y + 21`; a theme row: label 13/400 `k-ink` at `(24, y + 15)` fitted to 248. Cells centred
at `(cx, y + 11)`: kept `rect(cx - 7, y + 4, 14, 14)` rx 3; dropped the same rect as a dropped mark; added a diamond
of half-size 7; unlisted a circle r 1.5 `k-mut` (6.33:1 light, 7.65:1 dark: small and quiet, but it prints). Parts:
36 rows (group rows count) per part, column groups of 20; part title suffix ` (rows {a}–{b} of {T})` and/or
` (fanfics {a}–{b} of {n})` (T = all rows, group rows included). `W = max(480, 280 + cw n + 104)`, then the width rule
of 2.4; `H = 156 + 22 rows + 8` (at most 956).

Tooltip per cell: `{theme}: “{fic}” keeps it`, `… drops it`, `… adds it`, `… does not mention it`.

Table / CSV (`table_themes`): `Theme`, `In the original` (`yes` for the rows of the first group, else empty), one
column per compared fanfic (`Kept`,
`Dropped`, `Added` or empty, by the cell rule above), `How many` (int: for original themes the compared fanfics that
keep it; for the others the compared fanfics whose cell is `added`).

Empty: E0, E1, E4.

```
[■ Kept] [▨ Dropped] [◆ Added] [· Not mentioned]
                                     Wake/  Nurse/ Rival/ How many/
From the original
  love                               [■]    [■]    [■]    3 of 3 keep
  feud                               [■]    [▨]    [■]    2 of 3 keep
  fate                               [▨]    [■]    [▨]    1 of 3 keep
Added by fanfics
  mercy                              [◆]     ·      ·     1 of 3 add
```

### 2.12 Graph 8: Agreement between fanfics (`08-agreement`)

Question: which fanfics retell the original in the same way, and which differ most from each other?

Measure (exact): for compared fanfics A and B, over every canon beat e with weight `w_e`,

```
agree(A, B) = 1 - Σ w_e · |v_A(e) - v_B(e)| / Σ w_e
same(A, B)  = number of canon beats with rel_A(e) == rel_B(e)
```

(v from 2.1: same 1, altered 0.6, inverted 0.3, dropped 0). 1 means both treat every beat alike; 0 means one keeps
every beat the same and the other drops all of them. Computed in integers (2.1): `an(A, B) = Σ w2_e · |v10_A(e) -
v10_B(e)|` (an int) and `agree = 1 - an / (10 · Σ w2_e)`; pairs are compared (most alike, most different, closest
partner) by `an` only, never by the float. Σw = 0 (no canon beats) gives `agree` None and `an` None (graph empty,
E2). Example: fa-fb `an` 280, fa-fc 148, fb-fc 284, Σw2 = 67.

Form: lower-triangle heatmap matrix (sequential bins, 2.3) for 3 or more compared fanfics: rows = fanfics 2..n, columns
= fanfics 1..n-1, cell (i, j) for i > j, figure printed in the cell when it fits. With exactly 2 compared fanfics a
1-cell matrix would be a one-bar chart: the HTML shows a stat block instead (4.2) and no SVG is made.

Geometry: legend (y 0..24): the five bins (the subtitle already says what agreement is; the legend ends at 416).
Rotated column headers (fanfic labels) in the band y 28..152 (`hb = 152`). `cs = min(56, floor(560 / (n - 1)))`; `x0 = 212`, `y0 = 156`. Row labels 13/600 `k-ink`
at `(16, y0 + cs (i - 1) + cs / 2 + 4)` fitted to 184. Cell `rect(x0 + cs j + 1, y0 + cs (i - 1) + 1, cs - 2, cs - 2)`
rx 3 class `k-q{bin}`; figure `pct(agree)` 12/600 class `k-q{bin}t`, centred, only when `cs >= 36`.
`W = max(480, 212 + cs (n - 1) + 104)`, then the width rule of 2.4; `H = 156 + cs (n - 1) + 8`. Up to 20 compared
fanfics this is one part (`cs >= 29`). More than 20: fanfics are cut into blocks of 20 in report order; for each pair
of blocks (row block a, column block b, b <= a, in order a then b) one part with `cs = 28` (so a full 20-column block
is `212 + 560 + 104 = 876` wide): the lower triangle when a == b, the full block when a > b; part title suffix
` (fanfics {rows a1}–{a2} against {b1}–{b2})`.

Tooltip per cell: `“{A}” and “{B}” agree on {pct} of the canon ({same} of {plural(N, 'beat')} treated the same
way)`.

Table / CSV (`table_agreement`): `Fanfic A`, `Fanfic B`, `Agreement`, `Beats treated the same way`, `Canon beats`,
`Differ most at` (the pair's first three difference beats, 2.16, as `{num}. {title}` joined `; `). Rows: every pair
(i < j in report order).

Empty: E0, E1, E2, E5 (fewer than 2 compared).

```
[■0–19% ■20–39% ■40–59% ■60–79% ■80–100%]
                        Wake/   Nurse/           (rotated)
The Nurse's Tale        [58%]
Rival Roasters          [78%]   [58%]
```

### 2.13 Graph 9: Where the fanfics disagree (`09-disagreement`)

Question: at which canon beats do the fanfics part ways?

Measure (exact): for a canon beat e and the set C of compared fanfics (|C| >= 2),
`D(e) = mean over unordered pairs {A, B} ⊂ C of |v_A(e) - v_B(e)|` (0: all treat it alike; 1: some keep it the same
and some drop it). Computed in integers (2.1): `dn(e) = Σ over pairs |v10_A(e) - v10_B(e)|` (an int) and
`D = dn / (10 · pairs)`. Ranking: beats with `dn > 0`, sorted by (`-dn`, `-w2`, canon number). The graph shows the
first 10 beats, plus every further beat whose `dn` equals the 10th beat's `dn`, up to 20 rows in all, so beats that
are exactly as contested are not cut by canon number. If beats with that `dn` are still left out (more than 20 in
all), the figure gets (in HTML, a `<p class="fnote">` inside the figure, before any "Not shown" note; not in the SVG)
exactly `{plural(k, 'more beat')} with {pct(D)} disagreement {is_are(k)} left out of the graph; the numbers below list
every beat.` (k = the left-out beats with that `dn`; render builds the note from `d['disagree']` and
`d['shown_disagree']`.)

Form: ranked horizontal bars for D (one series: `k-ink`, no legend entry) beside the beat's relation cells per fanfic
(as graph 3), so the reader sees both how much and how the fanfics disagree.

Geometry: legend (y 0..24): `Same beat`, `Altered`, `Inverted` (with its texture overlay), `Dropped`. Header band
y 28..152: text `Disagreement` 12/600 `k-mut` at `(228, 148)`; rotated fanfic headers over the cells. Rows of 22px
from y 156: number right-aligned at x 36 (12/600 `k-mut`), title at x 44 fitted to 172 (weights styled as graph 3:
bold major with the marker, gray details; the subtitle says so), bar `bar_path(228, y + 5, max(1, 100 D), 12, 4)`
`k-ink`; figure `pct(D)` 12/600 `k-ink` at `(bar end + 6, y + 15)`; cells from `x0 = 376` as graph 3 (`cw` rule,
inverted with its texture overlay, column groups of 20, suffix ` (fanfics {a}–{b} of {n})`).
`W = max(480, 376 + cw n + 104)`, then the width rule of 2.4; `H = 156 + 22 rows + 8` (at most 604).

Tooltips: bar `Beat {num}, {title}: disagreement {pct(D)}`; cells as graph 3.

Table / CSV (`table_disagreement(d)`, the same uniform signature as the other tables): `#`, `Canon beat`, `Weight`,
`Disagreement`, one column per compared fanfic (relation label). Rows: every canon beat with `D > 0` in ranking order,
in HTML and CSV alike (the example: 19 rows).

Empty: E0, E1, E2, E5, E6 (every D is 0).

```
[■ Same beat] [■ Altered] [■ Inverted] [▨ Dropped]
                          Disagreement           Wake/ Nurse/ Rival/
10  Mercutio killed       ██████ 67%             [■]   [▨]    [■a]
16  The Friar's potion    ██████ 67%             [■]   [■a]   [▨]
22  Juliet's suicide      ██████ 67%             [▨]   [■]    [▨]
```

### 2.14 The timeline map (appendix, `10-timeline-map`)

The existing export map drawn with every lane, as the rest of the report covers every fanfic:
`mapsvg.export_svg({**p, 'hidden': []}, tw, 1, None)['svg']` (zoom 1, first fanfic bold; `p` itself is not changed).
Its text then goes through the XML-invalid character cleaning of `svg.text` (U+0000-U+0008, U+000B, U+000C,
U+000E-U+001F, U+FFFE, U+FFFF → U+FFFD; mapsvg only escapes), loses the bidi controls of 2.1 (its header sentence
quotes fanfic titles too) and goes through `svg.mend_cuts`, before it is inlined and before it is written. The map
fits its labels as the page does (`fit_text`, in UTF-16 units), so a cut may fall inside an emoji or a flag;
`mend_cuts` removes what such a cut leaves right before a `…`: a lone surrogate or the U+FFFD `export_svg` writes for
one, a dangling U+200D, the unpaired regional indicator that ends a run, then the whitespace before the `…`
(`Roses 🌹🌹🌹🌹�…` becomes `Roses 🌹🌹🌹🌹…`). Text without such a cut is unchanged. It is
drawn in light colours only: in HTML it sits in `<figure class="map">` (white card, CSS 4.2); in the ZIP it is
`charts/10-timeline-map.svg`, unchanged apart from that cleaning and mending (README says it is light only). Caption (exact):
`The timeline at zoom 1 (major and minor beats).`

### 2.15 Empty-state messages (exact)

| Code | When | Message |
|---|---|---|
| E0 | the project has no fanfics (`t == 0`) | `There are no fanfics in this project yet.` |
| E1 | fanfics, none compared (`t > 0 and n == 0`) | `Nothing to show yet: no fanfic has been compared with the original.` |
| E2 | the original's analysis has no beats (`N == 0`) | `The original's analysis has no beats.` |
| E3 | no canon characters and no new characters | `The comparisons list no characters.` |
| E4 | no theme rows | `The original and the comparisons list no themes.` |
| E5 | fewer than 2 compared fanfics | `Compare at least two fanfics to see how they differ from each other.` |
| E6 | every D(e) is 0 | `The fanfics treat every canon beat the same way.` |

The first matching code in the order of each graph's "Empty:" list wins. Every graph's list starts with E0 (or E0, E1),
so a project with no fanfics always shows E0.

### 2.16 Derived numbers used by graphs and sentences

**Consensus** (|C| >= 2): `all_keep` = canon beats every compared fanfic keeps (same or altered); `all_drop` = beats
every compared fanfic drops; `only_one` = beats exactly one compared fanfic keeps, with that fanfic. All in canon
order.

**Out-of-order beats** of a compared fanfic. `M` = its matched fic beats in the fanfic's event order, `s[i]` = the
canon index (0-based) of `M[i]`'s match. Longest non-decreasing subsequence by dynamic programming:
`L[i] = 1 + max(L[j] for j < i with s[j] <= s[i])` (1 if none); `pred[i]` = among the j reaching that max, the one
with the largest `s[j]`, then the largest j; the end is the i with the largest `L[i]`, then the largest `s[i]`, then
the smallest i. Following `pred` from the end gives the kept set K; every other index is **out of order**
(`moved = len(M) - len(K)`). For an out-of-order beat i: if the last kept index before i has `s > s[i]`, its
reference is that beat and the phrase is `now comes after`; else the first kept index after i with `s < s[i]` and
`now comes before`; else (cannot happen with this algorithm) no reference. `dist = |s[i] - s[ref]|`. `again` = some
kept index (in K) has the same canon beat: the fanfic also tells this canon beat in its place, so this telling is a
repeat, whichever of the two is the stronger match (`is_best` is not used: a later, stronger telling of a beat that is
also told in place is still a repeat, not a move). Out-of-order beats are listed by (`-dist`, i).

Expected results (0-based indexes; `test_data.py` asserts them): `[5, 1]` → K {0}, index 1 `now comes after` 0, dist
4; `[1, 3, 2]` → K {0, 1}, 2 after 1, dist 1; `[0, 2, 1, 3]` → K {0, 1, 3}, 2 after 1, dist 1; `[2, 2, 1]` → K {0, 1},
2 after 1, dist 1; `[3, 1, 2]` → K {1, 2}, 0 `now comes before` 1, dist 2; `[0, 5, 0]` → K {0, 1}, 2 after 1, dist 5
(and `again` is true: index 0 tells the same canon beat in its place, whether or not index 2 is the best match).

**Timing**: over `M`, `shift = fic pos - canon pos` (raw), `drift = score['drift']` (= mean |shift|),
`mean_shift` = mean shift, `earlier` / `later` = the number of beats with `shift < 0` / `shift > 0`, `biggest` = the
beat with the largest |shift|, ties the earliest in M.

**Pair differences**: canon beats with `rel_A != rel_B`, sorted by (`-|v10_A - v10_B|`, `-w2`, canon number).

**Additions ranking** (summaries): new fic beats sorted by (weight rank major 0, minor 1, detail 2; then the fanfic's
report-order index; then the beat's index in the fanfic's events).

---------------------------------------------------------------------------------------------------------------------

## 3. Summaries

All sentences are built by `summary.py` from `build_report_data`'s dict; no model is called. Functions return plain
text (no markup); render escapes for HTML and Markdown. Every number in a sentence is in a table of the report.

### 3.1 Helpers (exact)

- `plural(n, word)`: `f'{n} {word}'` plus `s` unless `n == 1` (words used: beat, canon beat, new beat, more beat,
  fanfic, character, point, other pair).
- `join(items, cap=5)`: 0 items `''`; 1 item `a`; 2 `a and b`; 3..cap `a, b and c`; more than cap: the first cap
  joined with `, ` then ` and {k} more` (`a, b, c, d, e and 3 more`).
- `iso(s)`: `s` between U+2068 (first strong isolate) and U+2069 (pop directional isolate) when it holds a
  right-to-left letter (bidi class R or AL), else `s` unchanged; a right-to-left title then cannot pull the
  sentence's own words, numbers and other titles into its run. `Q(s)` = `“{iso(s)}”` (for a fanfic, `s` is its label,
  2.1); `R(e)` = `“{iso(canon title)}” (beat {num})`. Character names, renamed names, themes (F8-F13), the divergence
  (F2) and the s-original name, role and theme lists are written through `iso` too. Text with no right-to-left letter
  (the example's) is unchanged, and the bidi controls of 2.1 are already gone, so the isolates are always balanced.
- `P(v)` = `pct(v)`; `pts(x)` = `js_num(js_round(x))`, but `over 999999` when it rounds above 999999 and
  `under -999999` when below -999999 (positions are any finite number import keeps; two shifts near 1e308 even add up
  to an infinite drift, and the report writes neither `Infinity` nor `1e+308`); `pos(x)` = `pts(x) + '%'`;
  `points(x)` (x >= 0) = `plural(int(js_round(x)), 'point')`, or `over 999999 points`.
- pair phrases for a relation (used after `which {Q(fic)}`): same `keeps the same`, altered `alters`, inverted
  `turns around`, omitted `drops`; departure verbs (F1): altered `alters`, inverted `turns around`, omitted `drops`.
- `is_are(n)`: `is` / `are`; `does_do(n)`: `does` / `do` (singular when `n == 1`).
- `allfics(n)`: `Both fanfics` when `n == 2`, else `All {n} fanfics`.
- Pairs are compared by the integer `an` (2.12): most alike = smallest `an`, most different = largest `an`, ties the
  first in pair order (i < j, report order). Ties for sentences are grouped by the printed `pct(agree)`, as O2 groups
  by `pct(overall)`.

### 3.2 Overall summary: `overall_summary(d) -> list[str]`

In this order; a sentence whose condition fails is left out.

| # | Condition | Template |
|---|---|---|
| O1 | always | First part: `N == 0`: `The original, {Q(otitle)}, has no beats.`; `N == 1`: `The original, {Q(otitle)}, has 1 beat, a major one.` (`M == 0`: `…, has 1 beat, not a major one.`); `N >= 2`: `The original, {Q(otitle)}, has {N} beats, {M} of them major.` (`M == 0`: `…, none of them major.`; `M == N`: `…, all of them major.`). Then one of: `t == 0`: ` The project has no fanfics yet.`; `n == t`: ` All {t} fanfics are compared with it.` (`t == 1`: ` Its one fanfic is compared with it.`; `t == 2`: ` Both fanfics are compared with it.`); `n == 0`: ` None of its {t} fanfics are compared with it yet: {state lists}.` (`t == 1`: ` Its one fanfic is not compared with it yet: {state lists}.`); else ` {n} of {t} fanfics {is_are(n)} compared with it; {state lists}.` |
| O2 | `n >= 2` | top group T = compared fanfics whose `pct(overall)` equals the first's; bottom group B likewise for the last. `len(T) == 1`: `{Q(top)} is the closest retelling ({P} similar)`; else `{join(Q…)} are the closest retellings ({P} similar)`. Then, when the last fanfic is not in T: ` and {Q(bottom)} the loosest ({P}).` (`len(B) > 1`: ` and {join(Q…)} the loosest ({P}).`), else `.` |
| O2b | `n == 1` | `{Q(label)} is {P(overall)} similar to the original.` |
| O3 | `n >= 2`, `N > 0` | `all_keep` non-empty: `{allfics(n)} keep {plural(k, 'canon beat')}, the same or altered: {join(R…)}.` Empty: `No canon beat is kept by every fanfic.` (`n == 2`: `No canon beat is kept by both fanfics.`) |
| O4 | `n >= 2`, `N > 0`, `all_drop` non-empty | `{allfics(n)} drop {plural(k, 'canon beat')}: {join(R…)}.` |
| O5 | `n >= 2`, `N > 0`, `only_one` non-empty | `{plural(k, 'canon beat')} {is_are(k)} kept, the same or altered, by only one fanfic: {join(items)}.` item: `“{title}” (beat {num}, in {Q(fic)})` |
| O6 | `n >= 2` | T = total new beats over compared fanfics; items from the additions ranking (2.16), item `{Q(beat title)} in {Q(fic)} ({WLBL[weight]})`. `T == 0`: `None of the fanfics adds beats of its own.` (`n == 2`: `Neither fanfic adds beats of its own.`). `T == 1`: `Only {Q(fic)} adds a beat of its own: {Q(beat title)} ({WLBL[weight]}).` `T` 2 or 3: `Together the fanfics add {T} beats of their own: {join(items)}.` `T > 3`: `Together the fanfics add {T} beats of their own; the biggest are {join(items[:3])}.` |
| O7 | `n >= 3`, `N > 0` | If every pair has the same `pct(agree)`: `Every pair of fanfics agrees on about {P} of the canon.` Else best and worst as 3.1; `kb` / `kw` = the number of other pairs whose `pct(agree)` equals the best's / the worst's: `The two most alike are {Q(A)} and {Q(B)}, which agree on {P} of the canon{tb}; the most different are {Q(C)} and {Q(D)} ({P}{tw}).` with `tb` = ` (as {does_do(kb)} {plural(kb, 'other pair')})` when `kb > 0`, else nothing, and `tw` = `, the same as {plural(kw, 'other pair')}` when `kw > 0`, else nothing. |
| O8 | `t > 0` and `n == 0` | `Compare a fanfic in Sources, then export again to see the differences.` |

State lists (O1): groups in the order not compared yet, needs comparing again, not analysed yet, each
`{join(Q…)} {is_are(k)} not compared yet` / `{join(Q…)} {needs|need} comparing again` / `{join(Q…)} {is_are(k)}
not analysed yet`, joined with `; `.

### 3.3 Per fanfic: `fic_summary(d, fid) -> {'headline': str, 'verdict': str, 'lines': list[str]}`

Not compared: `headline` = `''`, `verdict` = `''`, `lines` = one of `Not analysed yet.`, `Not compared with the
original yet.`, `Needs comparing again: the original or this fanfic changed since the last comparison.`

Compared: `headline` = `{P(overall)} similar.` (rendered bold); `verdict` = `verdict_for(f, score)` (the stored
verdict, else the score-built one; HTML and Markdown put it after the headline, 4.2, 4.3); `lines` = F1..F14 in this
order (skipped when the condition fails):

| # | Condition | Template |
|---|---|---|
| F1 | `N > 0` | `div` None: `It keeps every canon beat the same.` `div` major: `Its first change to a major beat comes at {R(div)}, which it {verb}.` `majT == 0`: `Its first change comes at {R(div)}, which it {verb}.` Otherwise: `It keeps every major beat the same; its first change comes at {R(div)}, which it {verb}.` verb from `divRel`: altered `alters`, inverted `turns around`, omitted `drops`. |
| F2 | `al.divergence.strip()` non-empty | `The comparison notes: {divergence}` (text as stored, nothing appended) |
| F3 | `majT > 0` | `k` = major beats kept (same or altered). `k == majT`: `It keeps all {majT} major beats, the same or altered.` (`majT == 1`: `It keeps the one major beat, the same or altered.`) `k == 0`: `It keeps none of the {majT} major beats.` (`majT == 1`: `It does not keep the one major beat.`) Else `It keeps {k} of the {majT} major beats, the same or altered.` |
| F4 | some major beat inverted or dropped | `It ` + join of the present parts `turns around {join(R…)}` and `drops {join(R…)}` with ` and ` + `.` (canon order inside each list) |
| F5 | always | no new beats: `It adds no beats of its own.` Else `It adds {plural(k, 'beat')} of its own: {join(items)}.`, item `{Q(title)} ({WLBL[weight]}, at {pos(pos)})`, items sorted by weight rank then event order |
| F6 | `len(M) >= 2` | `moved == 0`: `It keeps the canon's order for every beat it retells.` Else `It tells {plural(moved, 'beat')} out of canon order: {items}.` with at most 3 items joined `; `, then `; and {k} more` when more. Item: `{R(canon beat of the moved one)} {phrase} {R(reference)}`; when the moved fic beat is a repeat (`again`, 2.16): `{R(canon beat)} comes up again {after|before} {R(reference)}` (`after` for `now comes after`, `before` for `now comes before`). |
| F7 | `len(M) >= 1` | b = the biggest-shift beat (2.16), c its canon beat. `len(M) == 1` (one retold beat, so no average, no "mostly", no "biggest"): `js_round(drift) < 5`: `The one canon beat it retells, {R(c)}, falls at about the same point of the story as in the original ({points(drift)} away).` Else `The one canon beat it retells, {R(c)}, comes at {pos(fpos)} against {pos(cpos)} in the original ({points(drift)} earlier\|later).` (earlier when its shift is negative). `len(M) >= 2`: when `js_round(drift) < 5` **and** `|shift(b)| < 10` (graph 4's direct-label threshold, so the sentence and the graph agree): `The canon beats it retells fall at about the same points of the story as in the original (on average {points(drift)} away).` Else `The canon beats it retells sit on average {pts(drift)} points away from their place in the original{dir}; the biggest shift is {Q(fic beat title)} at {pos(fpos)} against {pos(cpos)} for {R(canon beat)}.` with dir `, mostly earlier` when `mean_shift <= -5` and `earlier > len(M) / 2`, `, mostly later` when `mean_shift >= 5` and `later > len(M) / 2`, else nothing (a mean alone does not show what most beats do, nor that one beat moved far: 14 beats in place and one 64 points away average 4) |
| F8 | some present character | r = the present one with the lowest `match`, ties canon order; name `{canon name}` plus ` (as {fic name})` when renamed; figs = `traits {P} alike, motives {P}`; missing = some canon character is absent or not listed. Two or more present: `match >= 0.8`: `The characters stay close to the original; the least close is {name}: {figs}.`, or, when missing, `The characters who appear stay close to the original; the least close is {name}: {figs}.` (the close ones are only those who appear; F9 and F10 name the others). `match < 0.8`: `The character who moves furthest from the original is {name}: {figs}.` (not "most changed": the comparison may still rate that character `Faithful`). Exactly one present: when missing, `{name}, the only canon character who appears, stays close to the original: {figs}.` (`match < 0.8`: `… moves away from the original: {figs}.`); when the original has that one character only, `{name} stays close to the original: {figs}.` (`… moves away from …`). |
| F9 | some absent | `{join(names)} {does_do(k)} not appear.` |
| F10 | some unlisted | `The comparison does not mention {join(names)}.` |
| F11 | some new characters | `k` new characters, `u` of them unnamed (`fname` None). Items: the named ones in `al.chars` order, then, when `u > 0`, one item `an unnamed character` (`u == 1`) or `{u} unnamed characters`. All unnamed: `It adds an unnamed character.` (`u == 1`) or `It adds {u} unnamed characters.` Else `It adds {plural(k, 'character')}: {list}.` where `list` = `join(items)` when there are at most 5 items, else the first 5 items joined with `, ` then ` and {k - 5} more` (the unnamed item, always last, is then among the cut ones, so the count is of characters). |
| F12 | some renamed | `Renamed: {join(items)}.` item `{canon name} is now {fic name}` |
| F13 | always | `Themes kept: {join(shared) or 'none'}. Dropped: {join(dropped) or 'none'}. Added: {join(added) or 'none'}.` (join with cap 100: every theme listed, as stored; graph 7's cell rule, 2.11, says the same for every theme) |
| F14 | `n == 2`, `N > 0` | `It agrees with {Q(other)} on {P} of the canon.` |
| F14b | `n >= 3`, `N > 0` | over the other compared fanfics' agreement with this one: if the highest and lowest `pct(agree)` are equal: `It agrees with each of the other fanfics on about {P} of the canon.` Else `Of the other fanfics it is most like {join(Q(B…))} ({P} agreement) and least like {join(Q(W…))} ({P}).`, where B / W = the others whose `pct(agree)` equals the highest / lowest, in report order. |

F7 writes `1 point` / `5 points` from the rounded number (`0 points` when it rounds to 0).

F6 with a repeat that is the stronger match: a canon beat told in its place (altered) and again later (the same beat)
is `{R(c)} comes up again after {R(ref)}` (`again`, 2.16), not `now comes after`: the beat is still told in its place.

### 3.4 Per pair: `pair_summary(d) -> list[str]`

`N == 0` or `n < 2`: `[]`. Pairs: when `n <= 6`, every pair (i < j, report order). When `n > 6`: the most alike pair,
the most different pair (3.1), then for each fanfic in report order its closest partner's pair (smallest `an`, ties
report order), skipping pairs already listed. Sentence:

`{Q(A)} and {Q(B)} agree on {P(agree)} of the canon and treat {same} of its {plural(N, 'beat')} the same way.`
followed by one of: no difference: ` They treat every canon beat the same way.` (and the first sentence is still
written); else ` They differ most on {items}.` with at most 3 items joined `; ` and the last with `; and `, item
`{R(e)}, which {Q(A)} {phrase_A} and {Q(B)} {phrase_B}` (pair phrases of 3.1; 3 items: `{i1}; {i2}; and {i3}`;
2 items: `{i1}; and {i2}`; 1 item: `{i1}`).

Appendix A lists the exact sentences for the example project; `tests/report/test_summary.py` checks them.

---------------------------------------------------------------------------------------------------------------------

## 4. Output formats

### 4.1 Kinds and file names

| Kind | Content-Type (HTTP) | File name (`exports.file_name`) | Bytes |
|---|---|---|---|
| `report` | `text/html; charset=utf-8` | `<slug>-comparison-report.html` | `build_report_html(p, date_text, tw)` as UTF-8 (lone surrogates -> U+FFFD) |
| `reportzip` | `application/zip` (no charset) | `<slug>-comparison-report.zip` | `build_report_zip(p, date_text, tw)` |

`exports.SUFFIX` gains `'report': '-comparison-report.html'` and `'reportzip': '-comparison-report.zip'`.

### 4.2 `report.html`

One file: inline CSS, inline SVG, no `<script>`, no web font, nothing loaded from anywhere: no `src=`, `href=`,
`url(` or `@import` points anywhere but `#…` (the SVG namespace `xmlns="http://www.w3.org/2000/svg"` is an identifier,
not a request). User text may contain any characters, URLs included; it is only text. Structure (exact element order; `{…}` escaped with
`jscompat.esc` after `svg.text`'s character cleaning):

```
<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="color-scheme" content="light dark">
<title>{name} – comparison report</title><style>{REPORT_CSS}</style></head><body>
<header><h1>{name}</h1><p class="meta">Comparison report, exported {date_text} from Canon Beat Mapper.</p>
<div class="kpis">{tiles}</div></header>
<nav class="toc"><h2>Contents</h2><ol>{<li><a href="#s-…">{section title}</a></li> per section}</ol></nav>
<main>{sections}</main>
<footer><p>Made with Canon Beat Mapper. Numbers are worked out from the stored analyses and comparisons; see How the
numbers are worked out.</p></footer></body></html>
```

`name` = `js_str(p['name'])` if truthy else `Untitled project`. KPI tiles (`<div class="kpi"><span class="v">{value}
</span><span class="l">{label}</span></div>`), in this order, so the header already shows how far apart the fanfics
are: `Canon beats` value N; `Fanfics compared` value `{n} of {t}`; `Similarity` value
`{P(lowest overall)}–{P(highest overall)}` over the compared fanfics when `n >= 2` (just `{P}` when both print the
same, and when `n == 1`; the tile is left out when `n == 0`); `Kept by every fanfic` value `{len(all_keep)} of {N}`
when `n >= 2` and `N > 0`. Values use proportional figures.

Sections (id, `<h2>` title, contents), each `<section id="{id}">`:

| id | Title (exact) | Contents |
|---|---|---|
| `s-summary` | `Summary` | `<ul class="sum">` one `<li>` per O-sentence |
| `s-original` | `The original` | `<p>` `{Q(otitle)}` + ` by {author}` when set + `.`; logline in `<p><em>…</em></p>` when set; summary `<p>` when set; `<p>Themes: {join(themes, 100) or 'none'}.</p>`; `<p>Characters: {items joined ', ', or 'none'}.</p>` with item `{name} ({role})`, or `{name}` alone when the role is empty |
| `s-scores` | `Scores` | graph 1 |
| `s-beats` | `What happens to the canon's beats` | graphs 2 and 3 |
| `s-timing` | `Timing and order` | graph 4 |
| `s-closeness` | `How close the matched beats stay` | graph 5 |
| `s-characters` | `Characters` | graph 6 |
| `s-themes` | `Themes` | graph 7 |
| `s-pairs` | `The fanfics compared with each other` | graph 8 (or, when `n == 2` and `N > 0`, the stat block `<div class="stat"><span class="v">{P}</span><span class="l">Beat agreement between {Q(A)} and {Q(B)}</span></div>`; when `n == 2` and `N == 0`, the E2 message in its place), graph 9, then `<ul class="sum">` with the pair sentences (left out when `pair_summary` returns `[]`) |
| `s-fics` | `Each fanfic in detail` | per fanfic in report order: `<article class="fic"><h3>{label}</h3><p class="meta">{by author · }{state label}</p>` then for compared: `<p><strong>{headline}</strong> {verdict}</p>` and `<ul class="sum">` with `lines` (F1..F14); not compared: `<p>{line}</p>` |
| `s-map` | `Timeline map` | 2.14 |
| `s-method` | `How the numbers are worked out` | `<p>` per paragraph of 4.5 |

A graph in HTML (each part its own figure):

```
<figure class="chart" id="f-{cid}"><figcaption><b>{part title}</b><span>{subtitle}</span></figcaption>
{svg.wrap(part, standalone=False)}{graph 9's <p class="fnote">{k} more beats …</p> if any}{<p class="fnote">Not shown: …</p> if any}</figure>
<details class="nums"{ open if rows <= 30}><summary>Show the numbers ({plural(rows, 'row')})</summary>
<div class="tw{print class}"><table>{thead, tbody}</table></div></details>
```

The table follows the last part of the graph (one table per graph, from 5.4). Titles and subtitles (exact):

| Graph | Title | Subtitle |
|---|---|---|
| 1 | `How close each fanfic is to the original` | `Overall similarity and its parts, from 0 to 100%. Longer bars are closer to the original.` |
| 2 | `Canon beats kept, changed and dropped` | `Each bar splits the original's {plural(N, 'beat')} by what the fanfic does with them. The right column counts the beats each fanfic adds, on the same scale.` |
| 3 | `Canon beat by beat` | `One row per beat of the original, one column per fanfic. Bold rows are major beats; gray rows are small details.` |
| 4 | `Where the canon's beats land` | `Each dot is a fanfic beat matched to a canon beat. On the diagonal it happens at the same point in both stories; above it, later in the fanfic; below it, earlier.` |
| 5 | `Similarity of the matched beats` | `How closely each fanfic's version matches each canon beat, as the comparison judged it. A corner mark means the fanfic turns the beat around.` |
| 6 | `Characters, fanfic by fanfic` | `How well each character's traits and motives survive, from 0 to 100%.` |
| 7 | `Themes kept, dropped and added` | `The original's themes first, then themes only the fanfics have.` |
| 8 | `How alike the fanfics are` | `Agreement: how similarly two fanfics treat the canon's beats, from 0 to 100%.` |
| 9 | `Where the fanfics disagree most` | `The canon beats the fanfics treat most differently, with what each one does. Bold rows are major beats; gray rows are small details.` |

Table HTML: `<thead><tr><th>…</th></tr></thead><tbody><tr><td>…</td></tr></tbody>`; cells formatted by column kind
(5.4); numeric cells get `class="n"` (right-aligned, tabular figures).

`REPORT_CSS` (required rules; builders may add rules that do not change these):

```
:root{color-scheme:light dark;<light variables of 2.3>}
@media (prefers-color-scheme:dark){:root{<dark variables>}}
body{margin:0 auto;max-width:960px;padding:24px 20px 48px;background:var(--bg);color:var(--ink);
 font:16px/1.55 Overpass,Arial,Helvetica,sans-serif}
h1{font-size:32px;line-height:1.15;margin:0 0 4px}  h2{font-size:22px;margin:40px 0 8px;padding-top:12px;
 border-top:2px solid var(--ink)}  h3{font-size:18px;margin:24px 0 4px}
.meta,.fnote,figcaption span,.kpi .l{color:var(--mut);font-size:14px}
.kpis{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}
.kpi{border:1px solid var(--line);border-radius:12px;padding:10px 14px;min-width:140px}
.kpi .v{display:block;font-size:28px;font-weight:800}  .stat .v{font-size:48px;font-weight:800;display:block}
figure.chart{margin:16px 0;break-inside:avoid;overflow-x:auto}  figcaption b{display:block;font-size:16px}
figure.chart svg{display:block;width:100%;height:auto}
.tw{overflow-x:auto}  table{border-collapse:collapse;font-size:13px;margin:8px 0}  th,td{padding:4px 8px;
 border-bottom:1px solid var(--line);text-align:left;vertical-align:top}  th{color:var(--mut);font-weight:600}
td.n{text-align:right;font-variant-numeric:tabular-nums}
.empty{color:var(--mut);font-style:italic}
figure.map{background:#ffffff;border-radius:12px;padding:8px;overflow-x:auto}
figure.map svg{display:block;max-width:none;height:auto}
h1,h2,h3,p,li,figcaption,summary,.kpi,.stat{overflow-wrap:anywhere}
<CHART_CSS: the k-* rules of 2.4, including the texture rules of 2.3:
 @media print{.k-ti{display:inline}} @media (forced-colors:active){.k-chart{forced-color-adjust:none}.k-ti{display:inline}}>
@media print{:root{<light variables again>}  @page{size:A4;margin:14mm}
 body{max-width:none;padding:0}  nav.toc{display:none}  h2,h3{break-after:avoid}
 figure,.kpis,.stat,article.fic{break-inside:avoid}  details:not([open]){display:none}
 figure.map svg{max-width:100%}  a{color:inherit;text-decoration:none}
 .tw{overflow:visible}  table{width:100%;font-size:10px}  th,td{padding:2px 4px;overflow-wrap:break-word}
 .tw.wide{page:wide}  .tw.xwide th,.tw.xwide td{overflow-wrap:anywhere}  .tw.xwide td.n{overflow-wrap:break-word}}
@page wide{size:A4 landscape;margin:14mm}
```

Two additions are part of the required rules: `h1,h2,h3,p,li,figcaption,summary,.kpi,.stat{overflow-wrap:anywhere}`
(screen and print), so an unbroken long word or URL in a project name, title, author, verdict or note wraps inside the
column instead of widening the page on a phone (table cells are left out: on screen a table scrolls in its `.tw`); and
the table rules at the end of the print block, because a printed table cannot scroll: `overflow-x:auto` would cut its
last columns at the page edge. A table that prints (30 rows or fewer) shrinks to the A4 column at 10px and wraps at
spaces. Its wrapper's **print class** (`render.print_class`) comes from an estimate of its whole-word width
(`render.print_width`: per column the widest word of the head and the cells as the HTML shows them, measured with
`width()` at 12px (600 for the head, 400 for cells) and scaled by 10/12, CJK and Hangul characters counting one by one,
plus 9px of padding and border; the estimate runs about 10% over Chromium's layout): up to 720, none (portrait, whole
words); up to 1064, ` wide` (the table prints on landscape A4 pages, whose column is 1017px, still with whole words);
above, ` wide xwide` (landscape, and cells may break inside words, numbers excepted, so no column is lost).

The inline SVG root gets `style="max-width:{W}px;min-width:{n(min(W, 640))}px"` (2.4: a narrow chart does not
stretch, a wide one scrolls inside its figure on a phone instead of shrinking); the standalone root does not.
Print: closed `<details>` (tables over 30 rows) are left out of print, open ones print with every column (above); no
graph needs a table to be read in print (every mark colour is at least 3:1, inverted has its texture, dropped its hatch). Every graph part fits
an A4 page at the print scale (W 880 -> 688 CSS px, about 0.78; the A4 column is wider than the 640px minimum, so
print is not affected by it): no part's body is taller than 960px (2.4).

### 4.3 `summary.md`

```
# {name}

Comparison report exported {date_text} from Canon Beat Mapper.

## Summary

- {O1}
- {O2} …

## Graphs

![{part title}](charts/{file}) (one line per chart file in ZIP order, blank line between)

## Scores

| Fanfic | Similarity | Beats kept | Order | Motives | Characters | From canon | Timing shift | First departure |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| {label} | 76% | 67% | 99% | 71% | 72% | 94% | 20 | 21. Romeo's suicide (inverted) |
| {label} | {state label} | | | | | | | |

## The fanfics compared with each other        (only when pair_summary is not [])

- {pair sentence} …

## Each fanfic

### {label}{ by {author}}                       (" by {author}" left out when empty or when the label already ends in " (by {author})")

**{headline}** {verdict}

- {line} …                                      (lines = F1..F14; not compared: the single line as a paragraph)

## How the numbers are worked out

{4.5 paragraphs, blank line between}
```

Markdown escaping, `md(s)`: `\` -> `\\`, then each of `` ` * _ ~ [ ] < > | # `` gets a `\` in front; line breaks in
user text become a space. Applied to every user text (the project name, `date_text`, titles, labels, names, notes,
verdicts, divergence, themes) and to sentences after they are built from them (the sentence builders return plain
text; `build_report_md` escapes each sentence once). The bold headline is written `**76% similar.**` around the
escaped text. `build_report_md(p, date_text, tw=None)` builds the charts too (with `tw`), only to list the chart files
under `## Graphs`.

### 4.4 `reportzip`

ZIP entries, all under the folder `{base}/` where `base` = the file name without `.zip`, in this order:

1. `README.txt`
2. `report.html` (the same bytes as the `report` kind)
3. `summary.md`
4. `charts/{NN}-{name}.svg` for each graph part in graph order (`charts/{NN}-{name}-{part}.svg` when the graph has
   more than one part); graphs with no parts (empty) have no file; `charts/10-timeline-map.svg` last (the cleaned
   map text of 2.14).
5. `data/{NN}-{name}.csv` for graphs 1-9, always (header row only when empty).

Each SVG file is `svg.wrap(part, standalone=True)`: it carries `STANDALONE_CSS` (2.4 rules plus `:root{light vars}`
and `@media (prefers-color-scheme:dark){:root{dark vars}}`), so it follows the viewer's light or dark mode in a
browser and falls back to the light presentation attributes elsewhere.

CSV: one header row, then data rows; `\n` line ends, no BOM, no trailing newline (as the beat matrix). Every text
cell that is not empty, header cells included, is written by `tables.csv_cell` in double quotes with each `"` doubled
(after the formula guard below; OWASP: wrap each cell in double quotes), so a spreadsheet that splits on commas and
on other characters as well (LibreOffice's default separators are comma, semicolon and tab; space, `|` and others
can be added) keeps it one cell; an empty text, None and every number are written without quotes. `exports.csv_cell`
(the beat matrix) is unchanged (6.1). Ratios written `f'{v:.4f}'`, positions and points `svg.n(v)` (empty when not
finite: a drift overflowed from huge hand-edited positions), ints as ints, None as empty.

Formula guard (`tables.formula_guard`, OWASP "CSV injection"): a spreadsheet runs a cell that starts with `=`, `+`, `-`
or `@` as a formula, so every **text cell** of these CSV files, header cells included (the fanfic labels head columns),
gets an apostrophe (`'`) in front, before the quoting above, when

- its first character is a tab (U+0009) or a carriage return (U+000D), whatever follows; or
- its first character that is not blank or invisible is `=`, `+`, `-` or `@`, a character whose NFKC form starts
  with one of them, or an apostrophe. With Python 3.13 (Unicode 15.1) these NFKC forms are exactly the full-width
  `＝` U+FF1D, `＋` U+FF0B, `－` U+FF0D and `＠` U+FF20; the small forms U+FE62, U+FE63, U+FE66 and U+FE6B;
  superscript and subscript plus and equals U+207A, U+207C, U+208A and U+208C; two and three consecutive equals
  signs U+2A75 and U+2A76; and the Hebrew alternative plus sign U+FB29 (`test_tables.py` checks this list against
  the code). A text that already starts with an apostrophe gets one more, so that the guard never makes two texts
  the same cell: `=Juliet` is written `"'=Juliet"` and `'=Juliet` `"''=Juliet"`.

Inside a text cell the same apostrophe goes right after each semicolon, tab, carriage return and line feed whose
following text, past blank or invisible characters and double quotes, starts with a formula sign or an apostrophe as
above: `Brawl;=1+1` is written `"Brawl;'=1+1"`, `a; -b` `"a;' -b"`, `a;"=b` `"a;'""=b"`, `a\n=b` `"a\n'=b"`, `a;'b`
`"a;''b"`; `1. A; 2. B` (graph 8's `Differ most at`), `a;b`, `a; b`, `a,=b` and `a =b` are unchanged. A spreadsheet
that does not split on commas (on `;` or tab only: Excel opening a CSV file where the list separator is `;`, as in
many European locales, or LibreOffice set so) cannot see where a quoted cell starts, so it starts a new cell after
any `;` or tab and a new row after any line break, inside a quoted cell too; each such cell then starts with the
apostrophe. Not covered: an import that splits on none of comma, semicolon and tab (on spaces only, say) or takes
another character than `"` as the string delimiter. The guard is one-to-one: dropping the apostrophe at the start and
the one right after each semicolon, tab, carriage return and line feed that has one gives the text back.

Blank or invisible (skipped before the sign is looked for, since a spreadsheet may trim them on import): whitespace
(`str.isspace()`: space, U+00A0, U+2000-U+200A, U+3000, line feed and the other line breaks, …), control characters
(Cc), format characters (Cf: the BOM U+FEFF, U+200B-U+200F, U+2060-U+2064, U+00AD, U+061C, U+180E, …) and the other
default-ignorable code points (U+034F, U+115F, U+1160, U+17B4, U+17B5, U+180B-U+180F, U+3164, U+FE00-U+FE0F, U+FFA0,
U+FFF0-U+FFF8, U+E0000-U+E0FFF). The apostrophe goes in front of the whole cell and the text after it is kept as
it is: `-` is written `"'-"`, `-5` `"'-5"`, ` =1` `"' =1"`, `=a,b` `"'=a,b"`, `@a"b` `"'@a""b"`; `a-b`, `x=y`,
`10 of 12`, `1. Street brawl` and U+2212 `−5` get no apostrophe (`"a-b"`, `"x=y"`, …). A text cell is a `str`
value, whatever its column's kind (`dropped` and `no score` in a ratio column are text cells; neither starts with a
sign). Cells written from numbers (int, ratio, pos and points values, such as the shift `-39` or a ratio `-0.2500`)
never get the guard nor quotes, so they stay numbers in a spreadsheet. The guard is for these CSV files only:
report.html, summary.md, the SVGs and README.txt show every text as it is, and the beat matrix (`exports.build_csv`,
`exports.csv_cell`) keeps the browser version's bytes (DESIGN 9.1).

README.txt (exact, `\n` line ends; in `{name}` and `{date_text}` every line break (`\r\n`, `\r`, `\n`) becomes a
space, so the header stays three lines):

```
Canon Beat Mapper comparison report
Project: {name}
Exported {date_text}.

report.html  The whole report: graphs, summaries and tables. Open it in a web browser. It needs no internet
             connection and prints to PDF.
summary.md   The summaries and the score table as Markdown text.
charts/      Each graph as an SVG image. In a web browser they follow your light or dark mode. The timeline map
             is in light colours only.
data/        The numbers behind each graph, as CSV files for spreadsheets. Text cells that start with
             = + - or @ have an apostrophe in front so spreadsheets do not run them as formulas; so does any
             = + - or @ that follows a semicolon, tab or line break inside a cell.

Files:
{one line per entry after README.txt, in ZIP order: '  {path relative to base}  {title}'}
```

Titles in the file list: `report.html` `The comparison report`; `summary.md` `The summaries as Markdown`; chart files
their part titles; `10-timeline-map.svg` `The timeline map`; CSV files `Numbers for: {graph title}`.

Determinism: `zipfile.ZipInfo(path, date_time=(1980, 1, 1, 0, 0, 0))`, `compress_type = ZIP_DEFLATED`,
`create_system = 3`, `external_attr = 0o100644 << 16`, written with `compresslevel=6`; no directory entries, no
comment. Text entries are UTF-8 (lone surrogates -> U+FFFD). The same project and date give the same bytes within one
Python build (zlib output may differ between zlib versions, so goldens compare entry names and contents, not the zip
bytes).

### 4.5 Method text (exact paragraphs, `s-method` and `summary.md`)

1. `exports.METHOD` (the existing similarity sentence).
2. `Keeps means the beat is still there, the same or altered. Turned around means inverted: the beat happens with the
   opposite outcome or meaning. Dropped means the fanfic has no match for it. A matched beat is one the fanfic keeps
   or turns around.`
3. `Fanfics are listed from the closest retelling to the loosest; those not compared come last.`
4. `Positions are how far through each story a beat happens, from 0% to 100%. A timing shift is the difference in
   points between a fanfic beat and the canon beat it matches.`
5. `Out of order: the fewest matched beats that must be set aside for the rest to follow the original's order.`
6. `Agreement between two fanfics: each canon beat scores 1 when a fanfic keeps it the same, 0.6 when altered, 0.3
   when inverted and 0 when dropped. Agreement is 100% minus the average gap between the two fanfics' scores, with
   major beats counting double and small details half.`
7. `Disagreement on a canon beat: the average gap between those scores over every pair of compared fanfics.`
8. `Beat similarity, character traits and motives are as the comparison judged them. A match set by hand counts as
   60% similar.`

---------------------------------------------------------------------------------------------------------------------

## 5. Code layout

New package `canon_beat_mapper/report/` (stdlib only; imports `scoring`, `model`, `mapsvg`, `textmeasure`,
`jscompat`, `exports.METHOD`/`file_name` lazily inside functions to avoid an import cycle, since `exports` imports
`report.render`; the report's CSV cells are quoted by its own `tables.csv_cell`, 4.4).

| Module | Public API | Owner |
|---|---|---|
| `__init__.py` | re-exports `build_report_data` (builder A, so A's modules import on their own); builder B adds `build_report_html`, `build_report_md`, `build_report_zip` when `render.py` lands | builder A, then B |
| `data.py` | `build_report_data(p: dict) -> dict` (pure; 5.2) | builder A |
| `summary.py` | `overall_summary(d) -> list[str]`, `fic_summary(d, fid) -> {'headline', 'verdict', 'lines'}`, `pair_summary(d) -> list[str]`, helpers `plural`, `join`, `ref` (3.1) | builder A |
| `tables.py` | `Table` dataclass, one `table_*(d)` per graph, all with the one signature `(d) -> Table` (5.4), `to_csv(t) -> str`, `to_html(t) -> str` | builder A |
| `svg.py` | `n`, `text`, `fit` (cuts on character boundaries, `cut_points`), `width`, `fit_label(tw, fic, max_w, size, wt)` and `fit_labels(tw, fics, max_w, size, wt, number) -> {fid: text}` (2.4), `wrap_lines(tw, s, max_w, size, wt) -> [str]`, `mend_cuts(s) -> str` (2.14), `hit_polygons(centres) -> [markup]` (2.4), `dropped_mini(x, y)` (2.8), `wrap(chart, standalone) -> str`, `legend(items, tw) -> tuple[str, float]` (markup, right end; 2.4), `patterns(cid) -> str` (hatch and inverted texture), `dropped_rect(cid, x, y, w, h) -> str`, `inv_overlay(cid, shape markup) -> str`, `diamond(cx, cy, r, cls) -> str`, `tri_down(cx, cy, k, cls) -> str`, `bar_path(x, y, w, h, r) -> str` (square left, rounded right, radius clamped), `rot_header(cx, hb, label, tw, fitted=None) -> str`, `nice_step(limit_fn) -> int` (the first of 1, 2, 5 × 10^k meeting a condition), `bin_of(r) -> int` (2.3), constants `LIGHT`, `DARK` (2.3 tables), `CHART_CSS`, `STANDALONE_CSS` | builder B |
| `charts.py` | `Chart` dataclass (5.3); `chart_scores`, `chart_fates`, `chart_coverage`, `chart_timing`, `chart_closeness`, `chart_characters`, `chart_themes`, `chart_agreement`, `chart_disagreement`, each `(d, tw) -> list[Chart]`; `CHARTS` = ordered list of `(NN, name, function, table function)` | builder B |
| `render.py` | `build_report_html(p, date_text, tw=None) -> str`, `build_report_md(p, date_text, tw=None) -> str`, `build_report_zip(p, date_text, tw=None) -> bytes`, private `_html(d, date_text, tw, parts) -> str` and `_md(d, date_text, parts) -> str` that the zip reuses with one `d` and one set of chart parts, `REPORT_CSS`, `EMPTY` (2.15), `METHOD_PARAS` (4.5) | builder B |

`tw` defaults to `textmeasure.DEFAULT_MEASURE`. Each public render function calls `build_report_data` once and builds
the charts once (`build_report_zip` builds `d` and the parts once and passes them to `_html` and `_md`).

Work split, in landing order. **Builder A**: `data.py`, `summary.py`, `tables.py`, `__init__.py` (re-exporting
`build_report_data` only); the quoting and formula guard of the report's CSV cells (`tables.csv_cell`,
`tables.formula_guard`, 4.4, 6.1; `exports.csv_cell` and the beat-matrix goldens unchanged);
`tests/report/bigproject.py`, `test_data.py`, `test_summary.py`, `test_tables.py`; the strings, fates.json and docs
(6.5). **Builder B**: `svg.py`, `charts.py`, `render.py`, the render re-exports in `__init__.py`; the integration of
6.1-6.3 (MIME, SUFFIX, `build_export`, route, CLI) and the updates of 8.2; then, after 6.1-6.3, the page buttons and
`saveFile` (6.4) and `tests/browser/test_report.py` (until the route accepts the kinds the buttons would only answer
`Export failed.`); `test_charts.py`, `test_render.py`, `test_perf.py`, `test_golden.py`, `regen.py`,
`render_check.py`. The dict of 5.2 is the contract: A lands `data.py` first (with `test_data.py`); B may start from
Appendix A's values with a stub. Neither changes the other's modules without telling the other; a needed change to
5.2 is made in this file first.

### 5.2 `build_report_data(p)` dict (the contract between the two builders)

```
{
 'name': str, 'otitle': str, 'oauthor': str, 'logline': str, 'osummary': str, 'othemes': [str],
 'canon': [{'id', 'num', 'title', 'summary', 'pos', 'x', 'weight', 'w', 'major', 'fn'}],   # canon order
 'N': int, 'M': int (major count),
 'chars': [{'id', 'name', 'role'}],                                                         # canon order
 'fics': [Fic],                       # report order, every fanfic
 'compared': [fid],                   # report order
 'pairs': [{'a', 'b', 'agree': float|None, 'an': int|None, 'same': int, 'diffs': [canon id]}],   # i < j, report order
 'disagree': [{'id', 'd': float, 'dn': int}],   # every canon beat with dn > 0, ranking order (2.13); [] when n < 2
 'shown_disagree': int,               # rows graph 9 draws (2.13: 10, more on ties, at most 20; 0 when empty)
 'consensus': {'all_keep': [canon id], 'all_drop': [canon id], 'only_one': [[canon id, fid]]},
 'themes': [{'key', 'label', 'canon': bool, 'cells': {fid: 'kept'|'dropped'|'added'|'unlisted'}}],   # compared fids; cell rule 2.11
 'additions': [[fid, fic beat id]],   # every new beat of compared fanfics, additions ranking (2.16)
}
Fic = {
 'id', 'title', 'label' (2.1), 'author', 'lane' (index in ficIds), 'state', 'state_label',
 # the rest only when state == 'compared' (else absent):
 'score': dict (score_fic's internal form), 'verdict': str, 'divergence': str,
 'rel': {canon id: rel}, 'v': {canon id: float},
 'best': {canon id: fic beat id},     # matched canon beats only; keys of score['best'] that are not canon ids are dropped
 'sim': {canon id: float|None},       # matched canon beats only (same, altered or inverted)
 'omit_note': {canon id: str},        # al.omitted, strings only
 'beats': [{'id', 'title', 'summary', 'pos', 'x', 'weight', 'major', 'kind': 'matched'|'new', 'o': canon id|None,
            'num': int|None, 'rel': 'same'|'altered'|'inverted'|'new', 'sim': float|None, 'note': str,
            'is_best': bool, 'shift': float|None, 'moved': bool}],   # the fanfic's event order
 'moved': [{'beat': fic beat id, 'o': canon id, 'ref': canon id|None, 'phrase': 'now comes after'|'now comes before'|None,
            'dist': int, 'again': bool}],
 'timing': {'drift': float, 'mean_shift': float|None, 'earlier': int, 'later': int, 'biggest': fic beat id|None},
 'charrows': [{'o', 'name', 'role', 'state': 'present'|'absent'|'unlisted', 'status_label', 'f': str|None,
               'fname': str|None, 'renamed': bool, 'traitSim': float|None, 'motiveSim': float|None,
               'match': float|None, 'kept': [str], 'lost': [str], 'added': [str], 'note': str}],   # canon order
 'newchars': [{'f', 'fname': str|None, 'added': [str], 'note': str}],   # al.chars order; o null or not a canon character id, f set, not absent
 'themes': {'shared': [str], 'dropped': [str], 'added': [str]},                                     # as stored
}
```

The dict holds only JSON types (so tests can compare it with a golden JSON). It does not hold the scores' `div` as an
event dict: `score` keeps it as the internal form, so the golden test drops `score` and checks `pct`s instead.

### 5.3 `Chart`

```
@dataclass(frozen=True)
class Chart:
    nn: int            # 1..9
    name: str          # 'scores', 'beat-fates', …
    cid: str           # 2.4
    part: int          # 1-based
    parts: int
    title: str         # part title: graph title plus the part suffix stated in the graph's "Parts" line (2.5-2.13)
    subtitle: str
    w: float
    h: float           # body height (without the standalone header)
    body: str          # the markup inside the root, after <defs> and the bg rect
    stitle: str = ''   # the title fitted to W - 32 for the standalone header
    ssub: tuple[str, ...] = ()   # the subtitle wrapped to W - 32 for the standalone header (2.4)
```

### 5.4 `Table`

```
@dataclass(frozen=True)
class Table:
    nn: int
    head: list[str]
    kinds: list[str]   # per column: 'text' | 'int' | 'ratio' | 'pos' | 'points'
    rows: list[list]   # values: str, int, float, or None
```

Formatting: HTML `ratio` -> `pct(v)`, `pos` -> `pos(v)`, `points` -> `pts(v)` (signed: `-39`; both capped at 999999 as
3.1), `int` -> `str`, str
cells unchanged (a str in a ratio column, such as `dropped`, is written as is), None -> empty. CSV: 4.4. Numeric
kinds get `class="n"`.

---------------------------------------------------------------------------------------------------------------------

## 6. Integration

### 6.1 `exports.py`

- `MIME` gains `'report': 'text/html'`, `'reportzip': 'application/zip'` (after `json`, in that order); `SUFFIX`
  as 4.1.
- `build_export`: `report`/`reportzip` need the original analysed (409 `not_analysed`, `Analyse the original
  first.`, as the other kinds); then `render.build_report_html(p, date_text, tw)` (encoded as the text kinds) or
  `render.build_report_zip(p, date_text, tw)` (bytes as they are). Content-Type: `MIME[kind] + '; charset=utf-8'`
  for every kind except `reportzip`, which is `application/zip`. `zoom` and `fic` are ignored for both.
- No compared fanfic (or no fanfic at all): the export succeeds (200) with the empty states of 2.15 and the summaries
  of 3.2 (O1, O8); nothing is refused.
- `csv_cell` and `build_csv` stay unchanged (the beat matrix keeps the browser version's bytes, DESIGN 9.1). The
  report's CSV files quote every text cell with their own `tables.csv_cell` and add the formula guard of 4.4; neither
  reaches the beat matrix.

### 6.2 `api.py`

Route 14 unchanged: `export_file` passes the two kinds to `build_export` (they are not `svg`); `date` is used as the
date text as today (`u16slice(…, 0, 100)`, else `local_date_text()`); no `X-CBM-*` headers. Its docstring names the
new kinds. DESIGN 5.2 note (14) lists the kinds `svg, html, md, csv, json, report, reportzip`.

### 6.3 `cli.py`

- `KINDS = ('svg', 'html', 'md', 'csv', 'json', 'report', 'reportzip')`.
- Usage line: `Usage: python -m canon_beat_mapper export PROJECT --format svg|html|md|csv|json|report|reportzip [options]`.
- The `--format` option help becomes exactly these two lines (the second indented 19 spaces, to the description
  column, like the `-o` line's continuation):
  ```
    --format <kind>  svg, html, md, csv or json; report (the comparison report, HTML) or reportzip (the report
                     bundle, ZIP) (required)
  ```
- Error: `--format is required: svg, html, md, csv, json, report or reportzip.` (exit 2).
- `--zoom` help unchanged (it says svg and html). `-o -` writes the zip bytes to stdout.

### 6.4 The page

`index.html` `#xList`, after the `md` button, two buttons (exact):

```
<button type="button" data-x="report"><b>Comparison report</b><span>HTML with graphs and summaries of every difference; prints to PDF</span></button>
<button type="button" data-x="reportzip"><b>Report bundle</b><span>ZIP with the comparison report, each graph as SVG and the numbers as CSV</span></button>
```

Builder B adds these after 6.1-6.3 (5.1). `doExport` and `exportFile` need no change (the kind goes into the URL; the
analysed check covers both). `saveFile` (in `web/app/dialogs.js`): when the plain download throws and
`kind === 'reportzip'`, toast (error style) `Downloads aren't available in this view. Export the comparison report
instead.` instead of `showOut` (a ZIP cannot be shown as text). The `#dlgExport` note stays as it is (the report
covers every fanfic and every beat, its timeline map included, as it says).

### 6.5 Strings and docs

- DESIGN.md 10.1, new rows (Old empty):
  `| export dialog buttons (new, REPORT.md) | | \`Comparison report\`, \`HTML with graphs and summaries of every difference; prints to PDF\`, \`Report bundle\`, \`ZIP with the comparison report, each graph as SVG and the numbers as CSV\` |`
  and `| toast, report bundle without downloads (new, REPORT.md) | | \`Downloads aren't available in this view. Export the comparison report instead.\` |`.
- DESIGN.md 10.2: in the `CLI (new, 9.4)` row replace `` `--format is required: svg, html, md, csv or json.` `` by
  `` `--format is required: svg, html, md, csv, json, report or reportzip.` ``; new row
  `| comparison report (new, REPORT.md) | | every text of REPORT.md 2, 3 and 4 (graph titles, legends, tooltips, empty states, sentences, README.txt, method) |`.
- Then regenerate `tests/golden/strings/fates.json` as `tests/golden/SOURCE.md` says:
  `python3 /tmp/claude-0/s/774633803909/scratchpad/py/spec/strings-harness/fates.py docs/port/DESIGN.md tests/golden/strings/fix3-literals.json > tests/golden/strings/fates.json`
  (from the repository root), put its new sha256 in the SOURCE.md files table, and add a line to the fates.json note
  ("Rerun after the comparison report (date): new rows …, the CLI row's format message; no `changed` or `removed`
  row changed, so no literal's fate moved."). `tests/test_strings.py` `test_new_page_texts_present` gains the four
  button texts in its existing list (they are in `index.html`, which its haystack covers). The toast is in
  `web/app/dialogs.js`, which that haystack (`WEB_FILES[:3] + WEB_FILES[5:]`: index.html, base.js, net.js, main.js)
  leaves out, so add after the loop:
  `dialog = ' '.join(haystacks('web/app/dialogs.js'))` and
  `assert pattern("Downloads aren't available in this view. Export the comparison report instead.")[1].search(dialog)`.
- DESIGN.md 9.1 table: two rows (`report`, `reportzip`: Content-Type, file name, builder `report.render…`); 9.4: the
  export line and the `--format` message as 6.3; new `### 9.5 Comparison report` with one paragraph: "The comparison
  report (`report`, `reportzip`) is specified in REPORT.md. It is new in the port (no browser-version golden); its
  goldens are made by the port and checked by eye (REPORT.md 8)."
- DECISIONS.md: `## D27 Comparison report` with three lines: new export kinds report and reportzip (REPORT.md);
  stdlib only, deterministic, no JavaScript in the file; colours are the page's relation colours (light altered one
  step darker, `#c98500`, for 3:1 on white) plus palette.md's blue ramp, validated.
- README.md: in the feature list, after the Exports bullet: `- **Comparison report.** Export → Comparison report (or
  Report bundle) writes one HTML file with graphs and plain-language summaries of how each fanfic differs from the
  original and from the others; the bundle adds each graph as SVG and the numbers as CSV.`; the CLI table row's
  formats become `svg\|html\|md\|csv\|json\|report\|reportzip`.

---------------------------------------------------------------------------------------------------------------------

## 7. Size limits and speed

| Item | Limit or rule |
|---|---|
| graph width | every graph SVG is at most 880px wide (the map appendix excepted), legend included (width rule, 2.4) |
| graph height | every part's body at most 960px (2.4): graph 1 at most 900, 2 at most 940, 3 and 7 at most 956, 4 at most 944, 5 at most 928, 6 at most 780, 8 at most 715, 9 at most 604 |
| canon beats | graph 3: 36 rows per part; graph 5: 50 beats per part (cells at least 12px wide); graph 9: 10 rows, more on ties, at most 20; graph 4: no limit (dots) |
| fanfics | graphs 3, 7, 9: column groups of 20; graph 6: groups of 6; graph 4: 9 panels per part; graphs 1 and 2: 24 rows per part; graph 5: 36 rows per part; graph 8: one matrix up to 20 (cell >= 29px), blocks of 20 beyond with cell 28px (2.12) |
| characters | graph 6: 14 canon characters per part |
| themes | graph 7: 36 rows per part |
| pair sentences | all pairs up to 6 compared fanfics, else at most `2 + n` (3.4) |
| lists in sentences | at most 5 items plus `and k more` (3 in O6 and F6; F11 counts characters) |
| tables | open by default up to 30 rows; larger ones closed (and left out of print) |
| speed | the example: report under 0.5 s, bundle under 1 s; 200 canon beats x 20 fanfics (`tests/report/bigproject.py`): report under 4 s and bundle under 6 s on the development container; tests fail only above 20 s (slow machines) |
| size | report.html for 200 x 20 under 8 MB |

Speed notes: compute `build_report_data` once per export; cache `width()` per (text, size, weight) within one export;
the LNDS is O(m²) per fanfic (m <= a few hundred).

---------------------------------------------------------------------------------------------------------------------

## 8. Tests

All under `tests/report/` (a package with `__init__.py`), pytest, run with the project venv. Goldens in
`tests/golden/report/`, made by `python -m tests.report.regen` (writes the goldens from the current code; run only on
purpose, after looking at the render check; it first runs checks (f) and (f2) of `test_charts.py` on the example and
writes nothing if either fails). `tests/golden/SOURCE.md` gets a row per golden file: "made by the port
(no browser-version source) with `python -m tests.report.regen`, checked by eye with `tests/report/render_check.py`
on <date>", with sha256.

### 8.1 Unit tests

- `test_data.py`: the example's dict against `golden/report/example-data.json` (with `score` removed); Appendix A
  values asserted literally (report order, agree values to 4 places, disagreement order, consensus, moved beats,
  timing, characters, themes). Edge projects built in the test: a stale fanfic, a not compared one, a not analysed
  one (states and labels; absent from `compared`); an original with no events; a match to a canon id that does not
  exist (counts as new); two fic beats matched to one canon beat (only the best sets `rel`/`sim`, both in `beats` and
  the timing, `drift == score['drift']`); `sim` missing, None, True, NaN, `"0.5"`, 1.4 -> None, None, None, None,
  None, 1.0; positions -5 and 130 (x clamped, shift raw); themes `Love`/` love ` share one key; a canon character
  without an entry (`unlisted`); an entry without `f` (`absent`); a new character whose `f` is not in the fic's chars
  (`fname` None); an `al.chars` entry whose `o` is not a canon character id (a new character); the LNDS expected
  results of 2.16 (`[5, 1]`, `[1, 3, 2]`, `[0, 2, 1, 3]`, `[2, 2, 1]`, `[3, 1, 2]`, `[0, 5, 0]` with the repeat's
  `again`); an original with 0 events and 3 compared fanfics (the dict builds; `pairs` have `agree` and `an` None,
  `disagree` and the consensus lists are empty); two fanfics titled `Juliet` with different authors (labels
  `Juliet (by …)`) and two with the same or no author (`Juliet`, `Juliet (2)`); labels unique across title groups
  (`Juliet`/ann, `Juliet`/bob, `Juliet (by ann)`/zed; `Juliet` by ann, bob, ann and `Juliet (2)`; `X`, `X`,
  `X (2)`; `X` by A, `X` by B, `X (by A)` by C), with no repeated column head in tables 3, 5, 7 and 9; themes that
  comparisons keep or drop although the original's list lacks them (original themes love, feud, fate; and a
  comparison's `shared` of `LOVE`, `mercy`) are in the first group and every `Added by fanfics` row has an `added`
  cell; an `al.chars` entry with an unknown `o`, no `f` and status `absent` is not a new character (nor in F11 or
  table 6); `again` when an in-place altered telling has a later, stronger `same` telling; bidi controls dropped from
  every user text; integer ties: four compared fanfics
  whose D values tie as integers although their float sums differ (e.g. 0.5666666666666667 and
  0.5666666666666668) rank by `-w2` then number; the example's `shown_disagree` is 13.
- `test_summary.py`: Appendix A sentences exactly; `plural`, `join` (0..7 items, caps; `join([]) == ''`); every O1
  form (`N` 0, 1 with `M` 0 and 1, `N >= 2` with `M` 0, some, all; `t == 0`; `n == 0` with `t` 1 and 3; `n == t`
  with `t` 1, 2, 3; mixed states with `n == 1` (`1 of 3 fanfics is compared`)); O2 ties (two fanfics with equal
  `pct`); n == 2 (`Both fanfics`, `No canon beat is kept by both fanfics.`, `Neither fanfic adds …`, F14, no O7); O6
  with T 0, 1, 2, 4; O7 with all pairs equal and with ties on both ends; F14b with equal and unequal ends (the
  example's fb line); F1 all four forms; F3 with `k` 0 and `majT` 1 and 3; F6 with a repeat (`comes up again after`);
  F6 with a later, stronger telling of a beat told in place (`comes up again after`); F7 both forms, the 5-point edges
  (drift 4.4999 / 4.5, mean shift -5 / 5, each with two retold beats) and the majority rule (shifts
  `[-60, 5, 5, 5, 5, 5]` give no dir; `[-6, -6, 1]` gives `, mostly earlier`), an outlier under a small mean (14 beats
  in place and one 64 points off; the 9 / 10 edge), the one-beat forms (2, 0.4, -29 and 15 points), huge positions
  (`over 999999`); F8 the 0.8 edge (The Nurse absent: the `who appear` form) and every form (all present, some absent,
  some not listed, one present with the others absent, close and not, an original with one character); F11 named plus
  unnamed, only unnamed (1 and 2), and more than 5 items; pair selection for n = 7; the 0-event original with 3
  compared fanfics: no O3, O4, O5, O7, F14, F14b, and `pair_summary` is `[]`.
- `test_charts.py`: for the example and the edge projects, every part of every graph: (a) the standalone SVG parses
  with `xml.etree.ElementTree`; (b) root width <= 880; (c) every attribute number parses as a float and is finite;
  (d) every element with `fill` or `stroke` other than `none`, `#000` with `fill-opacity="0"` or a `url(#…)` has a
  `k-*` class and its attribute equals `LIGHT` for that class; (e) every `<g class="k-m">` has a `<title>` first;
  (f) every `<text>` has font-size/weight in the allowed pairs and `x + width(text)` (for start anchors; centred and
  end anchors accordingly) inside `[0, W]` (rotated headers excepted); (f2) within one part, no two unrotated texts
  overlap: each text's box is `[x0, x0 + width] × [y - 0.75 size, y + 0.25 size]` with `x0` placed by `text-anchor`,
  and two boxes fail when they overlap by more than 0.5px in both directions (texts with `k-halo` may cover marks,
  never other text); (g) ids unique across all parts of one report; (h) the same call twice gives the same text;
  (i) empty states return `[]` (no fanfic, none compared, no canon beats, the 0-event original with 3 compared
  fanfics for graphs 2-9, one compared for graphs 8 and 9, all-agree for graph 9); (j) `bin_of`: r 0.7951 → `80%`
  and bin 5, 0.7949 → `79%` and 4, 0.3996 → `40%` and 3, and 0.795, 0.7999999999999999, 0.8 → `80%` and 5;
  (k) every part's body `H <= 960`, also on a 30-fanfic project (graphs 1 and 2 in parts of 24 rows, graph 5 of 36,
  graph 4 at most 9 panels, H 944). Folding on the big project: graph 3 has `ceil(200 / 36) = 6` parts, graph 5 four
  parts of 50 (every cell at least 12px wide), graph 4 `ceil(20 / 9) = 3` parts, graph 6 `ceil(20 / 6) = 4` groups,
  graph 8 one matrix with `cs == 29`. The example: graph 9 has 13 rows; graph 3's and graph 8's W are 480.
  Also: graph 2's tooltip says `1 of 1 canon beat` for a one-beat original; graph 1's figures sit nearer their own
  track than the next; graph 4's hit areas hold no other mark's centre (example, 12 long titles, `make_project(72, 5,
  seed=11)`, the big project); its `same timing` label, when drawn, is covered by no mark (the first panels of those
  projects) and the example keeps `(62, 70)`; its strip marks are all `dropped_mini` (no pattern fill); its legend has
  `Numbers are canon beats` exactly when a part has a direct label; every standalone header shows the whole subtitle
  (lines at 44 + 16 i, joined equal to `<desc>`, no `…`, H = body + 56 + 16 (lines - 1)); `fit` never returns half a
  surrogate pair, half a flag or a lone joiner or selector, equals `fit_text` on text without such characters, and the
  emoji-titled project's SVGs hold no U+FFFD; fanfic labels stay distinct in every part (five fanfics with two long
  titles; three `Romeo and Juliet` by different authors) and `fit_label` keeps ` (by bob)`; a project with two matched
  positions at 1e308 draws (`over 999999 points`). The edge projects of `test_every_part` include those, plus
  `long-tokens` and `big-positions`.
- `test_tables.py`: column heads and kinds per table; CSV quoting (every text cell quoted, `"` doubled; an empty
  text, None and numbers unquoted), ratio format `0.7600`, empty CSV for empty graphs is the header row only, with
  the fanfic columns when fanfics are compared (E2: 3, 5, 9; E4: 7; E5: 9 with one column; E6: 9); HTML escaping of
  `<&>"'`; a non-finite drift is an empty CSV cell and `over 999999` in HTML; the formula guard of 4.4: every sign
  (`= + - @`, tab, CR, full-width and the other compatibility forms) in a title, a fanfic label (header cells), a
  canon and a fanfic beat title, a character name, role, traits and note, a theme and an author
  (`project_formula_signs`), after each blank or invisible lead, on a cell that is only `-`; numbers (negative ones
  included) never guarded; the guard before quoting (comma, quote, `\n`, `\r`); the guard after `;`, tab, CR and LF
  inside a cell (past blanks, invisible characters and `"`); the guard one-to-one (labels `=X` and `'=X` stay apart);
  4.4's list of NFKC signs equal to the code's (a scan of every code point); the bundle of
  `project_separator_formulas` (formulas after `;`, tab, line breaks, `";` and `;"` in titles, roles, notes, themes
  and an author) read with the separators `,`, `,;\t`, `,; \t|:`, `, ` and `,|` (quotes honoured as LibreOffice or a
  lenient RFC 4180 reader does) and `;`, tab and `;\t` (also with quotes ignored): no cell runs as a formula; the
  beat matrix (`exports.build_csv`, `exports.csv_cell`) without it.
- `test_render.py`: report.html starts with `<!DOCTYPE html>`, has no `<script`, no `src=`/`href=` other than `#…`,
  no `url(` other than `url(#`, no `@import`; has `prefers-color-scheme`, `@media print`, `forced-colors`, every
  section id of 4.2 in order; a project whose names hold `<b>&"'`, `|*_#~`, a URL, a line break, a lone surrogate
  and U+0001 escapes correctly in HTML, SVG, Markdown, CSV and README.txt (every SVG still parses, the timeline map
  included, inline and as `charts/10-timeline-map.svg`); `summary.md` structure; the ZIP: entry names and order, `date_time`
  (1980, 1, 1, 0, 0, 0) for every entry, `create_system == 3`, `external_attr == 0o100644 << 16`, no directory
  entries, `report.html` entry == the `report` kind bytes, every chart entry == `wrap(part, True)`, README text;
  two builds give equal bytes; a U+202E in a title and in `date_text` reaches no file of the bundle, and a
  right-to-left title is isolated in the sentences; report.html, summary.md, the SVGs and README.txt are the same
  with the CSV formula guard switched off, and only the CSV entries change (4.4); the required CSS additions of
  4.2; the print classes (none in the example, ` wide` for the 12-fanfic tables, ` wide xwide` for a 120-letter
  author and for 20 fanfic columns); `build_export` of both kinds on positions at 1e308; the emoji-titled project's
  report and every bundle entry hold no U+FFFD and no unpaired regional indicator before a `…`, the timeline map
  included (`mend_cuts`, 2.14).
- `test_perf.py`: the big project's report and bundle within the limits of 7 (20 s hard limit), size under 8 MB.
- Goldens (`test_golden.py`): `example-report.html`, `example-summary.md`, `example-charts/*.svg`,
  `example-data/*.csv`, `example-zip-names.json` (the entry list) equal the code's output for the example at date text
  `24 December 2026`, with `DEFAULT_MEASURE`.
- `bigproject.py`: `make_big_project(n_beats=200, n_fics=20, seed=1) -> dict`, deterministic (`random.Random(seed)`),
  a normalized project (passes `normalize.hydrate` unchanged) with an analysed original (major every 4th beat, detail
  every 7th, 12 characters, 8 themes), every fanfic analysed and compared (relations drawn with probabilities same .4,
  altered .2, inverted .1, dropped .3; 10% new beats; some repeats; some sims missing; titles from 3 to 80
  characters, some with non-ASCII and `&<>`), one extra stale fanfic and one not compared.

### 8.2 Existing tests to update

- `tests/test_exports.py`: `KINDS` stays the five old kinds for the golden loops; the `MIME`/`SUFFIX` test becomes
  `tuple(exports.MIME) == tuple(exports.SUFFIX) == KINDS + ('report', 'reportzip')`; add file names
  `…-comparison-report.html` / `.zip`; `build_export` for both kinds on the example (Content-Type, name, 409 on an
  unanalysed project).
- `tests/api/test_projects_api.py`: the export route for `report` and `reportzip` on the example (200,
  `Content-Type`, `Content-Disposition: attachment; filename="romeo-and-juliet-three-fics-compared-comparison-report.html"`
  / `.zip`, `date=24 December 2026` appears in the HTML and the README) and 409 `not_analysed` on a project whose
  original is not analysed; bytes equal `build_export`'s.
- `tests/test_cli.py`: `export example --format report -o F` and `--format reportzip -o F` (bytes equal the route's
  for the same date text; the CLI date is `local_date_text()`, so compare with `build_export(…, date_text=
  local_date_text())`), `-o -` for reportzip, and the new `--format` error text in the two parametrized cases.
- `tests/test_strings.py`: 6.5.

### 8.3 Browser test (`tests/browser/test_report.py`, skipped without Playwright like the others; builder B, after 6.1-6.4)

On the example: open the Export dialog (`#bExport`); the two buttons exist with the exact texts; clicking
`[data-x=report]` downloads (`page.expect_download()`) a file named
`romeo-and-juliet-three-fics-compared-comparison-report.html` starting with `<!DOCTYPE html>` and the toast
`Saved romeo-and-juliet-three-fics-compared-comparison-report.html` is shown; `[data-x=reportzip]` downloads the
`.zip`, which `zipfile` opens and lists `README.txt`, `report.html`, `summary.md` first. On a new project whose original
is not analysed, `doExport('report')` shows `Analyse the original first.`. Then load the downloaded report in a new
page with JavaScript disabled and the network blocked (`context.route('**/*', abort)` except `file:`/`data:`): no
request is attempted and every graph's `<svg>` has a non-zero bounding box. Then, on report files built in the test:
with print media, every displayed table wrapper fits (`scrollWidth <= clientWidth`, the table no wider) at 688px for
those without ` wide` and at 1017px for those with it (the example, the 12 long titles, the long tokens); at 390x844 the
long-tokens report and the example do not scroll sideways; in graph 4 (example and 12 long titles), at the centre of
each mark's visible shape (scrolled into view) `elementFromPoint` finds that mark's group or another mark's visible
shape drawn on top, never another mark's invisible hit area.

### 8.4 Rendering check (must be run and looked at)

`tests/report/render_check.py` (not collected by pytest; its name does not start with `test_`). Run:

```
cd /home/user/cbm_py && PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
  /tmp/claude-0/s/774633803909/scratchpad/py/work/WP7/pwvenv/bin/python -m tests.report.render_check OUT_DIR
```

(run as a module from the repository root, because neither venv has the package installed and a plain script path
would put `tests/report`, not the root, on `sys.path`).

It builds the report and bundle for: the example; the big project; an edge project with no compared fanfic; one with
a single compared fanfic; one with two (the stat block); one with long and non-ASCII titles; five fanfics with two long
titles (labels told apart by their suffix); emoji-titled fanfics; unbroken long words (an underscored project name, a
one-word title, a 120-letter author, a URL in a verdict and a note). For each it writes, into
`OUT_DIR/<case>/`: `report.html`, the unzipped bundle, and with Chromium (Playwright sync API):

- full-page screenshots of `report.html` at viewport 1100x900, `device_scale_factor=1`, `color_scheme` `light` and
  `dark`, JavaScript disabled, every network request aborted (and counted: the script fails if any was attempted);
  one at 390x844 (phone) in light;
- a print-media screenshot (`page.emulate_media(media='print')`) of the example with `html{filter:grayscale(1)}`
  added: graphs 2, 3, 4 and 9 must tell same from inverted (texture and triangles) without colour;
- `page.pdf(format='A4', print_background=False)` in light with print media (emulated explicitly: `page.pdf` uses
  screen media after `emulate_media(media='screen')`), `report.pdf`, and the PDF page count printed;
- a screenshot of every standalone chart SVG (opened as a file, `device_scale_factor=1`) in light and dark;
- automatic checks in a second, JavaScript-enabled context, printed as PASS/FAIL lines: every `<text>` of every chart
  lies inside its SVG's viewBox (`getBBox`, rotated headers by their transformed box); no two `<text>` elements in one
  SVG overlap (`getBBox`; rotated headers by their transformed boxes; `k-halo` labels may cover marks but not text);
  no figure is wider than the content column; printed tables fit (as 8.3: 688px for tables without ` wide`, 1017px for
  those with it); at the 390px phone viewport the page has no horizontal overflow
  (`document.documentElement.scrollWidth <= 390`; only the figures scroll); no closed `<details>` is printed (PDF
  text extraction is not needed: compare the print-media DOM with `page.emulate_media(media='print')`).

The builders look at every PNG and the PDF of the example, the big project and the long-titles case in both modes
(method step 7: label collisions, geometry, overflow, dark-mode legibility, print page breaks), fix what they see, and
report what they checked. Nothing from this script is committed except the script itself.

---------------------------------------------------------------------------------------------------------------------

## Appendix A: expected values for the example project (`example`, date text `24 December 2026`)

Computed from `canon_beat_mapper/data/example.json` with the rules above (checked with a prototype of 2.16; the
builders' code must give exactly these).

- Report order: `fa` Wake Before Dawn (76%), `fb` The Nurse's Tale (72%), `fc` Rival Roasters (66%). N = 24, M = 12.
  Every title is unique, so every label is the title.
- KPI tiles: `Canon beats` 24, `Fanfics compared` `3 of 3`, `Similarity` `66%–76%`, `Kept by every fanfic` `8 of 24`.
- Agreement: fa-fb 0.5821 (58%, same 8, `an` 280), fa-fc 0.7791 (78%, same 15, `an` 148), fb-fc 0.5761 (58%,
  same 8, `an` 284); Σw2 = 67. Pair differences (first three, canon numbers): fa-fb 10, 22, 1; fa-fc 16, 2, 19;
  fb-fc 22, 2, 13.
- Disagreement, ranking order (canon number, D, dn): 10, 16, 22, 1, 2, 13, 7, 19 (each 0.6667, dn 20); 21 (0.4667,
  14); 3, 15, 18, 23 (each 0.4, dn 12); 6, 8, 11, 17, 24 (each 0.2667, dn 8); 20 (0.2, dn 6). Graph 9 shows 13 rows
  (the first 10 plus 15, 18 and 23, which tie with beat 3; no note, since none with that D is left out); the table
  has all 19 rows.
- Graph 4 sub-lines: fa `On average 20 points off · 1 beat out of order`, fb `On average 5 points off · 1 beat out of
  order`, fc `On average 3 points off · 1 beat out of order`.
- Consensus: all_keep 4, 6, 8, 11, 12, 14, 17, 24; all_drop 5, 9; only_one 2 (fc), 3 (fb), 7 (fb), 13 (fb), 15 (fb),
  19 (fa), 21 (fb), 22 (fb), 23 (fa).
- Out of order: fa: fic beat `e13` "Romeo spares Paris" (canon 20), `now comes after` canon 21, dist 1. fb: `e4`
  "Watch at the orchard wall" (canon 6), `now comes after` canon 7, dist 1. fc: `e13` "Paris bows out" (canon 20),
  `now comes after` canon 21, dist 1.
- Timing: fa drift 20.4375, mean shift -20.4375, earlier 15 of 16, later 0, biggest `e10` "Laid in the tomb" (37% vs
  76%, canon 17); fb drift 4.5333, mean shift -4.4, earlier 13 of 15, later 1, biggest `e17` "Carrying messages" (19%
  vs 28%, canon 7); fc drift 2.7143, mean shift 0.5714, earlier 4 of 14, later 8, biggest `e8` "Banned from the
  block" (55% vs 49%, canon 12).
- Characters: fa most changed Mercutio (0.7 / 0.5), absent The Nurse, new Balthasar; fb most changed Tybalt
  (0.4 / 0.35), absent Mercutio, new Lady Capulet and Susan; fc most changed Paris (0.5 / 0.3), new Rosie, renamed
  Friar Laurence -> Larry, The Nurse -> Nell, Lord Capulet -> Mr Capulet.

Overall summary (exact):

1. `The original, “Romeo and Juliet”, has 24 beats, 12 of them major. All 3 fanfics are compared with it.`
2. `“Wake Before Dawn” is the closest retelling (76% similar) and “Rival Roasters” the loosest (66%).`
3. `All 3 fanfics keep 8 canon beats, the same or altered: “Meeting at the feast” (beat 4), “Balcony vows” (beat 6), “Secret wedding” (beat 8), “Romeo kills Tybalt” (beat 11), “Romeo banished” (beat 12) and 3 more.`
4. `All 3 fanfics drop 2 canon beats: “Tybalt swears revenge” (beat 5) and “Romeo refuses to fight” (beat 9).`
5. `9 canon beats are kept, the same or altered, by only one fanfic: “Romeo pines for Rosaline” (beat 2, in “Rival Roasters”), “Paris asks for Juliet” (beat 3, in “The Nurse's Tale”), “The Nurse as go-between” (beat 7, in “The Nurse's Tale”), “Wedding night” (beat 13, in “The Nurse's Tale”), “The Nurse turns” (beat 15, in “The Nurse's Tale”) and 4 more.`
6. `Together the fanfics add 4 beats of their own; the biggest are “Flight from Verona” in “Wake Before Dawn” (major beat), “Alone in the nursery” in “The Nurse's Tale” (major beat) and “Susan's death” in “The Nurse's Tale” (minor beat).`
7. `The two most alike are “Wake Before Dawn” and “Rival Roasters”, which agree on 78% of the canon; the most different are “The Nurse's Tale” and “Rival Roasters” (58%, the same as 1 other pair).`

Wake Before Dawn (exact; headline `76% similar.`, `verdict` is its stored verdict; `lines`):

- `Its first change to a major beat comes at “Romeo's suicide” (beat 21), which it turns around.`
- `The comparison notes: Departs at the vault, about 60% through: Balthasar's delay lets Juliet wake before Romeo drinks, so neither lover dies.`
- `It keeps 10 of the 12 major beats, the same or altered.`
- `It turns around “Romeo's suicide” (beat 21) and drops “Juliet's suicide” (beat 22).`
- `It adds 1 beat of its own: “Flight from Verona” (major beat, at 82%).`
- `It tells 1 beat out of canon order: “Romeo kills Paris” (beat 20) now comes after “Romeo's suicide” (beat 21).`
- `The canon beats it retells sit on average 20 points away from their place in the original, mostly earlier; the biggest shift is “Laid in the tomb” at 37% against 76% for “Juliet's false death” (beat 17).`
- `The character who moves furthest from the original is Mercutio: traits 70% alike, motives 50%.`
- `The Nurse does not appear.`
- `It adds 1 character: Balthasar.`
- `Themes kept: love, feud and family. Dropped: fate, haste and death. Added: mercy and chance.`
- `Of the other fanfics it is most like “Rival Roasters” (78% agreement) and least like “The Nurse's Tale” (58%).`

The Nurse's Tale, selected lines (exact):

- `Its first change to a major beat comes at “Balcony vows” (beat 6), which it alters.`
- `It tells 1 beat out of canon order: “Balcony vows” (beat 6) now comes after “The Nurse as go-between” (beat 7).`
- `The canon beats it retells sit on average 5 points away from their place in the original; the biggest shift is “Carrying messages” at 19% against 28% for “The Nurse as go-between” (beat 7).` (drift 4.5333 rounds to 5, so the second form; mean shift -4.4, so no direction)
- `It adds 2 characters: Lady Capulet and Susan.`
- `It agrees with each of the other fanfics on about 58% of the canon.` (fa 0.5821 and fc 0.5761 both print 58%)

Rival Roasters, selected lines (exact):

- `Its first change to a major beat comes at “Secret wedding” (beat 8), which it alters.`
- `Renamed: Friar Laurence is now Larry, The Nurse is now Nell and Lord Capulet is now Mr Capulet.`

First pair sentence (exact):

`“Wake Before Dawn” and “The Nurse's Tale” agree on 58% of the canon and treat 8 of its 24 beats the same way. They differ most on “Mercutio killed” (beat 10), which “Wake Before Dawn” keeps the same and “The Nurse's Tale” drops; “Juliet's suicide” (beat 22), which “Wake Before Dawn” drops and “The Nurse's Tale” keeps the same; and “Street brawl” (beat 1), which “Wake Before Dawn” keeps the same and “The Nurse's Tale” drops.`

Closeness means (graph 5 `Mean`, over matched beats, inverted ones included): fa 0.7919 (79%), fb 0.7567 (76%),
fc 0.5371 (54%). Inverted cells with the corner mark: fa beats 20 (sim 0.5, bin 3) and 21 (0.55, bin 3); fc beats
20 (0.35, bin 2) and 21 (0.35, bin 2).

## Appendix B: validator runs (2026-12-24)

Validator: `node …/dataviz/scripts/validate_palette.js` (method's `color-formula.md`).

| Palette | Mode / surface | Result |
|---|---|---|
| `#1f6fd1,#c98500,#d42a5b` (same, altered, inverted) | light `#ffffff`, adjacent and `--pairs all` | PASS all (rerun 2026-12-24 for the darker altered); worst CVD ΔE 12.6 (`#d42a5b`↔`#c98500`, deutan; tritan 13.6); normal-vision 21.1; contrast all >= 3:1 (`#c98500` 3.07:1), no WARN |
| `#3d8ff0,#c48a0e,#ea5a86` | dark `#14161c`, adjacent and `--pairs all` | PASS all; worst CVD ΔE 10.7; normal-vision 19.4; contrast all >= 3:1 |
| `#1f6fd1,#c98500,#d42a5b,#9aa0a8` (plus gray) | light, `--pairs all` | FAIL chroma (gray, expected); CVD worst 12.6; normal-vision worst 16.0 (gray vs altered); contrast WARN gray 2.64:1 |
| the three plus gray `#6b717a` | dark | FAIL chroma (gray, expected); CVD gray vs inverted ΔE 3.4 FAIL: therefore dropped = hatch + outline, never a solid gray beside a hue |
| `#84b9f3,#519ced,#2370cd,#1757ac,#0e3d7e` | `--ordinal`, light | PASS (light end 2.06:1) |
| `#1757ac,#2370cd,#338ced,#6aabf1,#b6d5f8` | `--ordinal`, dark `#14161c` | PASS (dark end 2.58:1) |
| `#519ced,#1757ac` (traits, motives) | light | PASS; normal-vision ΔE 21.4; contrast WARN `#519ced` 2.87:1 (relief: printed figures) |
| `#1b64be,#519ced` (traits, motives) | dark `#14161c` | PASS; normal-vision ΔE 17.1 |
| `#121418,#1f6fd1` (new vs same) | light | CVD ΔE 38.0, normal-vision 39.3 |
| `#eceef2,#3d8ff0` (new vs same) | dark `#14161c` | CVD ΔE 30.6, normal-vision 34.1 (band and chroma FAIL: neutral, expected) |

Rejected on the way: dark traits/motives `#2370cd,#6aabf1` (`#6aabf1` above the dark band) and `#2370cd,#519ced`
(normal-vision ΔE 13.3 < 15); the light bin ramp starting at step 100 `#cce3fd` (1.31:1, below the 2:1 ordinal floor);
the page's light altered `#e89a00` for the report (PASS, but contrast WARN 2.32:1, and the tables that would relieve
it are left out of print when closed).

Contrast (WCAG, the validator's `contrast()`): same vs inverted 1.01:1 light (`#1f6fd1`/`#d42a5b`) and dark
(`#3d8ff0`/`#ea5a86`), hence the texture and shape cues of 2.3; texture line `#7a1834` 2.13:1 on light inverted,
3.14:1 on dark inverted; `--line` under ink 14.76:1 light, 11.54:1 dark; `--mut` 6.33:1 on white, 7.65:1 on dark;
`--rail` 1.87:1 on white (outlines only, never a mark alone). Graph 5 corner marks (`k-q{b}t` on `k-q{b}`): light
8.97, 2.87, 4.92, 7.01, 10.57; dark 7.01, 4.92, 3.43, 7.65, 12.17.

Text and labels (APCA |Lc|, larger wins): light `--ink` on white 105, `--mut` 81.5; dark `--ink` 95.7, `--mut`
54.5. Labels in fills: light same white 79 vs ink 30, altered (`#c98500`) white 62.6 vs ink 45.8, inverted white 78; dark same white
65, altered white 62, inverted white 65; bins light q1 ink 63, q2 white 60, q3-q5 white; dark q1-q3 white,
q4 ink 56 vs white 52, q5 ink 79. Text widths: Chrome's Arial measures 0.95-1.08 of the Overpass table at the six
pairs (DejaVu Sans 1.08-1.27, used only where Arial and Liberation Sans are missing): hence the 1.1 factor.

## Review notes

Two reviews (dataviz and data/integration) were applied on 2026-12-24; every issue not listed here was accepted as
proposed. Rejected or changed proposals, one line each:

- Data review, "geometry fails test (f)": `W = max(560, …)` and graph 4 `X = px + 56 + 2p` not taken; the 2.4 width
  rule fixes any legend, and the 198px plot (dataviz review) also stops the x tick `100` from running into `New`.
- Data review, "width limits" (2) right panel x 704..824 and (4) graph 4 at 6 panels per part: superseded by the
  one-scale rule of graph 2 and the 296px panel pitch (9 panels, H 944).
- Dataviz review, graph 2 one scale: `608 / (N + R)` lowered to 572 plus `444 / R` and a 128px left-header floor,
  since 608 lets a value label pass 880 (N 10, R 30); by the stated tick rule the example's right ticks are 0 and 2,
  not 0, 1, 2.
- Dataviz review, graph 9 ties: the HTML table lists every beat with D > 0 (not only the graph's rows) and the note
  points to it, because report.html alone has no CSV to point to.
- Data review, themes: renaming the group `Other themes` with a `keep or add` count not taken. The dataviz review's
  cell rule (a shared key the original does not list counted as added) was replaced after a later review: it put
  themes that comparisons only drop under `Added by fanfics` with `0 of 3 add`, and called `adds` what F13 calls
  `kept`. Groups now follow what the comparisons say (2.11), which keeps `Added by fanfics` and `{k} of {n} add` true.
- Dataviz review, light altered: the fallback (print every table) not taken, since `#c98500` was adopted.
- Dataviz review, graph 5: the other option (leave inverted beats out of the bins and the Mean) not taken; Appendix
  A's means stand.
- Dataviz review, graph 5 corner mark: the path follows the cell's 2px rounded corner (an arc) instead of a sharp
  corner that would stick out of it.
- Dataviz review, "unexplained encodings": DESIGN 10.2 needs no new text; its comparison-report row already covers
  every text of REPORT.md 2-4.
- Data review, O1 with `N == 1`: written `has 1 beat, a major one.` / `not a major one.` rather than
  `has 1 beat (major beat).`, which repeats the noun.
- Data review, F6 with nothing out of order: written `It keeps the canon's order for every beat it retells.` rather
  than `It tells the canon beats it retells in their original order.`, which reads as a repeat.
- Third review (2026-12-24), fixed: F8 claimed the characters stay close while most were absent (`who appear` and
  one-character forms); F7 hid a 64-point move under a small mean (the 10-point outlier rule) and spoke in the plural
  of one retold beat; graph 7's groups and F13 disagreed; F6 called a stronger repeat a move (`again` from K); labels
  could repeat across title groups; an absent leftover entry counted as a new character; graph 2's `1 of 1 canon
  beats`; empty graphs' CSV heads dropped the fanfic columns; printed tables lost columns (whole-word shrinking,
  landscape pages, breaking inside words only as a last resort); fitting cut off the ` (by …)` / ` (2)` that tells
  equal titles apart; graph 4's hit areas showed neighbours' tooltips (nearest-mark areas), its numbers had no key,
  its `same timing` label sat under dots and its 6x6 strip marks showed random pieces of the hatch; standalone
  subtitles were cut (wrapped now); fitting split emoji and flags (the report's own `fit`; the timeline map keeps the
  page's fitting and its copy in the report drops the half character a cut leaves, `mend_cuts`); graph 1's figures
  read as the next meter's; huge positions crashed the report (capped text); long words widened the page on a phone;
  a bidi override in a title mirrored whole sentences (controls dropped, right-to-left text isolated).
- CSV formula injection (OWASP "CSV injection"), added on request (2026-12-24): taken for the bundle's CSV files
  only. Their text cells, header cells included, get the apostrophe guard of 4.4 (numbers never, so they stay
  numbers); the beat matrix keeps the browser version's bytes (DESIGN 9.1), and the HTML report, summary.md and the
  SVGs show texts as they are.
- Review of the CSV guard (2026-12-24), fixed: a `;` or tab inside an unquoted text cell let a spreadsheet that splits
  on it (LibreOffice's default separators are comma, semicolon and tab) start a new cell with the `=` after it, so
  every text cell is quoted now, and for imports that split on `;` or tab only (and so cannot see the quotes) the
  apostrophe also goes after a `;`, tab or line break that a sign follows; the apostrophe made the labels `=X` and
  `'=X` the same cell, so a text that starts with an apostrophe gets one more; 4.4's list of NFKC signs left out
  U+2A75, U+2A76 and U+FB29, which the code guards (the list is complete now and checked by a test).
