# Spec: quick offline engine and scoring (index.html 1605-1809)

Area owner's spec for the Python port of Canon Beat Mapper. Source: `/home/user/fanfic_fix2/index.html` (read-only).
Everything here is deterministic and must give the **same output for the same input** as the JavaScript, which in
practice means emulating several JavaScript behaviours that a straightforward Python port gets wrong (section 2).

Companion files (written with this spec, in the same folder):

- `quickscore_ref.py`: a complete reference port of this area (about 700 lines). It reproduces the JavaScript
  bit for bit on all test inputs (section 9). The production module may restructure it, but should start from it.
- `quickscore_harness/`: the parity harness. `load.mjs` loads lines 465, 470, 475-484, 495-786 and 1605-1809 of
  index.html into Node unchanged; `gen.py SEED N out.json` makes random adversarial texts; `run_js.mjs in.json out.json`
  runs quickExtract, quickAlign, scoreFic, canonNum and verdictFor in Node; `cmp.py golden.json` compares the Python
  output with it. `golden_seed1.json` is a saved run (73 texts, 91 alignments, 186 score cases).
  `load_pairs.mjs`/`run_pairs.mjs` also dump the unrounded similarity pairs, for bit-level checks.

Line numbers below are index.html lines.

---------------------------------------------------------------------------------------------------------------------

## 1. Classification

| Name | Lines | Class | Notes |
|---|---|---|---|
| `STOPW` | 1606 | python | Stop-word set (218 words). Used by findNames (1641) and quickAlign toks (1717). Not by quickExtract's scoring. |
| `stem` | 1607 | python | Crude suffix stripper. Used by SYN construction, quickExtract, quickAlign. |
| `SYNG` | 1608-1619 | python | 22 concept groups. Key order matters (later groups overwrite earlier in SYN). |
| `SYN` | 1620 | python | stem -> group name (196 entries). Plain JS object: see the `constructor` quirk (2.10). |
| `CUEW` | 1621 | python | Cue weights per group (20 groups; `family` and `feud` have none, so they add 0). |
| `TRAITW` | 1622 | python | 95 trait adjectives (the literal has 96 words; `desperate` twice). |
| `CAPSTOP` | 1623 | python | 118 capitalised words never taken as names (literal has 119; `Later` twice). Case-sensitive. |
| `TITLEW` | 1624 | python | 28 lowercase titles (`lord`, `friar`, `mr`, ...). |
| `sentencesOf` | 1626-1630 | python | Sentence splitter with midpoint offsets. |
| `findNames` | 1631-1657 | python | Capitalised-phrase entity finder (up to 10 entities). |
| `quickExtract` | 1658-1709 | python | Story text -> analysis `an` (summary, logline, themes, chars, events). Inner helpers: `nameRe` 1663, `MOT` 1665, `fnAt` 1698, `mkTitle` 1699, `tName` 1705. |
| `quickAlign` | 1710-1761 | python | Two analyses -> alignment `al`. Inner helpers: `norm` 1711, `toks` 1715, `vec` 1724, `norm2` 1726, `cos` 1727, `NEG` 1732, `setOf` 1747, `jac` 1748, `mot` 1749. |
| `RELW` | 1764 | python | `{same: 1, altered: .6, inverted: .3}`. Only scoreFic uses it. The page's "How the scores are worked out" text (2187-2193) and the Markdown export's Method line (3166) state the same numbers in prose: keep them in step. |
| `WEIGHTW` | 1765 | python | `{major: 2, minor: 1, detail: .5}`. Same prose caveat as RELW. |
| `WLBL` | 1766 | page | `{major: 'major beat', minor: 'minor beat', detail: 'small detail'}`. Only display uses it (2145, 2157, 2724), as `WLBL[e.weight] || e.weight`. No export uses it today (Markdown/CSV print `e.weight` raw). Page is the source of truth. |
| `SC` | 1767 | page | Today a global `{ficId: score or null}` rebuilt by computeAll on every render(). In the port it becomes the page's copy of the scores the server sends; the page must no longer compute it. |
| `scoreFic` | 1768-1801 | python | (original story, fanfic story) -> score object or null. |
| `computeAll` | 1802 | python | Scores every fanfic in `ficIds` order. The server runs it whenever it sends project state (render() at 1813 calls it today). |
| `canonNum` | 1803 | both | 1-based index of a canon beat id in the original's `an.events` array, 0 if absent. Python needs it for exports (CSV, Markdown, HTML); the page uses it all over the display (1836, 2005, 2154, 2157, 2176, 2244, 2727). Python is the source of truth for the events order; the page computes it from the events array the server sends (same rule). |
| `verdictFor` | 1804-1809 | python | Verdict text. The page shows it (overview tab 2244) and the Markdown export uses it (3156). Server sends the string per fic (see Page needs); the page should not recompute it. |

Helpers from other areas that this code depends on (their exact behaviour is part of this spec): `clamp` (465),
`pct` (466, display/exports only), `trunc` (470), `REL` (478-484, display), `orig` (798), `fics` (799).

Counts: python 17, page 2, both 1, drop 0. Nothing in this area is claude.ai- or browser-specific.

---------------------------------------------------------------------------------------------------------------------

## 2. JavaScript behaviours the port must reproduce

Each item below was checked against Node 22 (V8). Items marked **(measured)** were shown to change outputs or raw
values on the harness inputs when done the "obvious" Python way.

### 2.1 Strings are UTF-16 code units (measured: 45 of 350 outputs wrong without it)
`length`, `slice`, `m.index`, regex character classes and quantifiers all count UTF-16 code units. An emoji or other
astral character counts 2. This changes sentence midpoints (`i`), `L = clean.length`, beat positions, bin edges,
`trunc` cut points, `t.length > 2`, and what `[^.;:!?,]{3,80}` in MOT captures (it can stop between the two halves of
a surrogate pair). Recommended technique (used in the reference port):

- `to_js(s)`: replace every astral character by its two surrogate code points (Python strings can hold lone
  surrogates). Run all of quickExtract on that representation; `len`, slicing, indices and `re` then behave as JS.
- `from_js(s) = s.encode('utf-16-le', 'surrogatepass').decode('utf-16-le', 'surrogatepass')` on every output string:
  pairs join again; a lone surrogate (from `trunc` or MOT cutting a pair) stays lone, exactly as JS keeps it.
- quickAlign works on analyses: convert all input strings with `to_js` and outputs with `from_js` (the reference port
  does this for both functions; it only matters for `trunc` of notes and name lowercasing).
- Output may contain lone surrogates (rare). Python must store/send them: `json.dumps(..., ensure_ascii=True)` writes
  them as `\udXXX` escapes, which `JSON.parse` and `json.loads` both read back. `ensure_ascii=False` + UTF-8 encoding
  would raise. (JS `JSON.stringify` writes the same escapes.)

### 2.2 Whitespace (measured: 42 of 350 outputs wrong with Python's `\s`/`strip()`)
JS `\s`, `trim()`, `trimEnd()` and `split(/\s+/)` use: `\t \n \v \f \r space      -   
      　 ﻿`. Python's `\s` and `str.isspace()`/`strip()` additionally include `\x1c \x1d \x1e
\x1f \x85` and lack `﻿` (verified by enumerating all code points). Use an explicit class
`[\t\n\x0b\x0c\r \xa0  -     　﻿]` wherever the JS has `\s`, and strip
with that exact character set for `trim`/`trimEnd`.

### 2.3 Regex flags, `\b`, `\w`, case-insensitivity (measured: 15 of 350 wrong without `re.ASCII`)
None of the regexes here has the `u` flag, so `\b` and `\w` are ASCII (`[A-Za-z0-9_]`), and `/i` folds only within
the rules of non-unicode JS (no `ſ`/`K`/`ı` matching ASCII letters). Compile every regex with `re.ASCII` (plus
`re.IGNORECASE` where JS has `i`) and replace `\s` by the class in 2.2. `re.ASCII` does not affect explicit non-ASCII
literals such as `’`, `“`, `—`.

### 2.4 `$` and `^`
No regex here has the `m` flag. JS `$` = end of input only. Python `$` also matches before a trailing `\n`: use `\Z`.
`^` is fine (start of string) as long as `re.MULTILINE` is not used.

### 2.5 `replace` without `g` replaces the first match only
Use `re.sub(..., count=1)` for every non-global `replace` (stem's possessive and suffix rules, mkTitle's three
replaces, findNames' possessive). `/[^a-z]/g` and `/\r/g` are global.

### 2.6 `Math.round` (measured on a 30-sentence text: Python `round()` gives 16 beats, JS 17)
`Math.round(x)` rounds halves up (towards +infinity): 16.5 -> 17, -2.5 -> -2. Python's `round()` rounds halves to
even. Also `math.floor(x + 0.5)` is wrong for 0.49999999999999994. Use:
`r = floor(x); if x - r >= 0.5: r += 1` (NaN and infinities pass through). Sites: 1687 (beat count), 1701 (pos),
1743 (sim), 1756 (traitSim, motiveSim), `pct`.

### 2.7 `Math.log` is fdlibm, not libm (measured: 882 of 3217 raw similarity values differ with `math.log`)
V8 (and SpiderMonkey) implement `Math.log` with fdlibm's `__ieee754_log`; glibc's `log` behind Python's `math.log`
differs in the last bit for about 8.5% of the arguments this code uses (`Math.log(3)` = 1.0986122886681096,
`math.log(3)` = 1.0986122886681098). `js_log` in `quickscore_ref.py` is a line-by-line port of fdlibm `e_log.c` and
matched V8 on all 180,299 values `1 + N/d` for N = 2..600, d = 1..N. Rounding to 2 decimals hides most differences
in stored output, but they decide ties in the pair sort and the `>= .12`, `>= .22`, `>= .4` thresholds.
(Safari's JavaScriptCore uses the system libm, so the browser app itself is not bit-identical across browsers;
Node/V8 is the reference.)

### 2.8 Summation order (measured: 1748 of 3217 raw values differ with `sum()`)
Python 3.12+ `sum()` of floats uses compensated (Neumaier) summation; JS `reduce((a, x) => a + x, 0)` is a plain
left fold. Every float accumulation must be an explicit loop in the same order as the JS: `norm2` (1726, over
`Object.values` insertion order), `cos` (1727, over `for...in` insertion order of `a`), `score` (1673-1676),
`drift` (1790), `wsum/got/cw/cs/ms`. Never `math.fsum`.

### 2.9 Expression shape (measured: 1109 of 3217 raw values differ for `s / (n2a * n2b)`)
Keep the JS operation order exactly: `s / norm2(a) / norm2(b)`; `.82 * sim + .18 * (1 - Math.abs(fe.pos - oe.pos) /
100)`; `b / n * L` (not `b * L / n`); `p.s.i / L * 1000`; `w * (a.traitSim + a.motiveSim) / 2`; the overall formula
left to right; `Math.min(3, cs.length * .8)` (2.4000000000000004 for 3 chars).

### 2.10 Plain-object prototype lookups
`SYN`, `df`, `v`, `surf` are plain objects, so a lookup of an inherited property name returns a function.
Reachable cases (all reproduced by the reference port, verified on harness inputs that contain them):

1. **`SYN['constructor']`**: `stem()` returns only `[a-z]*`, and `constructor` is the only all-lowercase
   `Object.prototype` member. A word stemming to `constructor` ("constructor", "constructors", "constructor's")
   gets `SYN[st]` = the `Object` function (truthy).
   - quickExtract (1673, 1704): no visible effect (`CUEW[k] || 0` gives 0; not a theme key).
   - quickAlign toks (1717): token key `'#function Object() { [native code] }'` (weight 1.6 as a `#` key), surface
     `'function Object() { [native code] }'`, so a note can read
     `Shares function Object() { [native code] }, arrives, builds; fic has late, slowly.` Emulate with a `syn_get`
     that returns that string for `constructor`.
2. **`mot()` (1749) with motive words** `constructor`, `hasOwnProperty`, `isPrototypeOf`, `propertyIsEnumerable`,
   `toString`, `toLocaleString`, `valueOf` (case-sensitive, raw words from `/[a-z]+/gi`): `df[k] || 1` is a function,
   so the weight is NaN and `v[k]` becomes a string (`"function ...NaN"`). Consequences: `norm2(v)` is
   `sqrt(NaN) || 1` = **1**; `cos(a, b)` is **NaN** if `a` (the canon motives' vector) has such a key, because `b[k]`
   is then truthy (own string or inherited function) and the product is NaN. If only `b` (fic) has one, the cosine is
   finite but divided by 1 instead of b's norm. Then `Math.min(1, NaN * 1.4)` = NaN, so `motiveSim` = NaN (stored;
   `JSON.stringify` writes `null`) and status = 'changed' (`(ts + NaN) / 2 >= .55` is false). The reference port uses
   a POISON marker for these keys. See open question 1.
3. Ids used as object keys (`status[b.o]`, `idx`, `opos`, `charMap[c]`, `WEIGHTW[e.weight]`, `RELW[b.rel]`) would
   hit the prototype only for ids/values like `constructor`; the app never produces such ids (`e1`, `c1`,
   `e`+random). Plain dict semantics are fine there.

### 2.11 `Math.min` / `Math.max` with NaN
JS returns NaN if any argument is NaN; Python's `min(1, nan)` returns 1. Use NaN-propagating helpers in `clamp`
and `mot` (measured: 15 of 350 wrong with Python `min`).

### 2.12 Sort stability and tie order
`Array.prototype.sort` is stable (ES2019+). Python `sorted`/`list.sort` are stable too, so use `key=` with the same
primary key and keep the input order the JS had. Ties that matter: findNames candidates (1650), entities (1656),
bins (1692, ties -> earlier sentence), traits (1686, ties -> first seen), themes (1706), `top` (1707), pairs (1730,
ties -> fic-event-major generation order), shared tokens by df (1736), canon by pos (1798).

### 2.13 Object/Map/Set iteration order
All keys here are non-numeric strings, so JS objects iterate in insertion order, like Python dicts. (Integer-like
keys such as `"7"` would iterate first in JS; event/char ids are never integer-like, see 8.) `new Map(...)` keeps
first-insertion order with last value; `new Set(...)` keeps first-insertion order.

### 2.14 Truthiness and `||`
`x || d` replaces `0`, `''`, `null`, `undefined`, `NaN` by `d`. Sites: `CUEW[k] || 0`, `df[k] || 1`, `|| 0` on `cut`,
`norm2(...) || 1`, `... - i || 1` (jac), `WEIGHTW[e.weight] || 1`, `surf[k] || (...)`, `charMap[c] || 'f' + c`,
`shared.join(', ') || 'little wording'`, `status[div.id] || 'omitted'`, `c.role || ''`, `e.outcome || ''`,
`text || ''`. Python `or` matches these when the values are numbers/strings/None (NaN is truthy in Python: only
`norm2` can see NaN, handled by the POISON rule).

### 2.15 Comparisons with undefined
`RELW[b.rel] > RELW[status[b.o]]` (1773) is false when either side is undefined (unknown rel). Python must not
compare None with a number (TypeError): treat as False.

### 2.16 Template literal coercion
`` `${e.title} ${e.summary} ${e.outcome || ''}` `` (1717) and `` `${fe.title} ${fe.summary}` `` (1739): a missing
field becomes the text `undefined`, `null` becomes `null`. All producers always set strings, so the port may assume
strings, but must not crash on None silently differently; see open question 5.

### 2.17 Numbers as text and JSON
- JS prints integral numbers without `.0` (`4`, not `4.0`), uses exponent form only below 1e-6 or from 1e21
  (Python repr switches below 1e-4 and from 1e16). Python must format numbers like JS wherever it turns them into
  text (verdict counts are ints; keep counts as `int`). `pos` values are `js_round(...) / 10`, a float in Python:
  write integral floats as ints in JSON so files match the JS byte for byte (`"pos": 4`).
- `NaN` cannot go into JSON: JS `JSON.stringify` writes `null`; Python `json.dumps` writes the invalid token `NaN`,
  which `JSON.parse` rejects. Convert NaN to `null` (use `allow_nan=False` to catch misses). Infinity never reaches
  output (`lowCut` is internal).

---------------------------------------------------------------------------------------------------------------------

## 3. Constants (exact values: copy the string literals from the lines given; `quickscore_ref.py` has them verbatim)

- `STOPW` (1606): `new Set('<218 lowercase words>'.split(' '))`.
- `TRAITW` (1622): 96 words split on `' '`, 95 distinct; includes `hot-headed` (hyphen kept, matched as one word).
- `CAPSTOP` (1623): 119 words, 118 distinct, capitalised, matched case-sensitively against the first token.
- `TITLEW` (1624): 28 lowercase words.
- `SYNG` (1608-1619), in this key order: `kill, die, live, love, marry, fight, escape, betray, discover, meet, sleep,
  reconcile, plan, family, feud, news, party, grief, rescue, power, secret, confess`.
- `SYN` (1620): `for (k, words) in SYNG (in order): for w in words.split(' '): SYN[stem(w)] = k`. Later wins: the
  only stem in two groups is `war` (fight, then feud) so `SYN['war'] = 'feud'`. 196 entries. Note several stems
  are not words (`marri`, `stabb`, `realis`, `dat`, `unit`), and `stem('news')` = `new`, so in quickExtract the
  common word "new" counts as a `news` cue (+1) and a theme-less concept (quickAlign skips it via STOPW).
- `CUEW` (1621): `{kill: 3, die: 3, marry: 2.5, betray: 3, discover: 2, fight: 2.5, escape: 2.5, meet: 1.6,
  love: 2, sleep: 1.6, reconcile: 2.5, plan: 1.2, rescue: 2.5, secret: 1, grief: 1.6, power: .8, party: 1,
  confess: 1.6, live: 1.6, news: 1}`.
- `RELW` (1764) `{same: 1, altered: .6, inverted: .3}`; `WEIGHTW` (1765) `{major: 2, minor: 1, detail: .5}`;
  `WLBL` (1766) as in the table.
- Theme keys (1704, in this order, membership only): `love, die, kill, feud, family, betray, escape, power, secret,
  grief, reconcile, marry`. `tName` (1705): `{die: 'death', kill: 'violence', marry: 'marriage', betray: 'betrayal',
  escape: 'escape', reconcile: 'reconciliation'}`; others keep the group name.
- Fixed strings: arc `'Not assessed by quick analysis.'`; engine `'quick'`; note pieces `'Shares '`,
  `'little wording'`, `'; canon has '`, `'; fic has '`, `'.'`; title ellipsis and `trunc` ellipsis are U+2026 `…`.

---------------------------------------------------------------------------------------------------------------------

## 4. Algorithms

Notation: "JS string" = UTF-16 code units (2.1); `WS` = the class from 2.2; all regexes `re.ASCII`.

### 4.1 `trunc(s, n)` (470, dependency)
`s = String(s ?? '')`; if `s.length > n`: `s.slice(0, n - 1).trimEnd() + '…'` else `s`. Result length can be less
than n (trailing whitespace removed before the ellipsis); a cut inside a surrogate pair leaves a lone high
surrogate before `…`.

### 4.2 `clamp(v, a, b)` (465, dependency) = `Math.max(a, Math.min(b, v))` with NaN propagation.

### 4.3 `stem(w)` (1607)
1. `w = w.toLowerCase()`; remove one trailing `’s` or `'s` (regex `[’']s$`, end of string only).
2. Delete every character not in `a-z` (so `hot-headed` -> `hotheaded`, `Romeo’s,` -> `romeos`).
3. If `len > 5`: remove the first-matching suffix of `(ingly|edly|ing|ed|ly|ies|es|s)$` (leftmost match position
   wins, then alternative order; e.g. `kisses` -> `kiss`, `parties` -> `part`, `running` -> `runn`).
   Else if `len > 3`: remove one trailing `s` (`news` -> `new`, `dies` -> `die`).
   Lengths <= 3 unchanged. Result is `[a-z]*`, possibly empty (e.g. for `---` or `’’’`).

### 4.4 `sentencesOf(text)` (1626-1630)
Regex (global) `[^.!?\n]+(?:[.!?]+["'”’)]*|\n|$)`. For each match: `t = m[0].trim()`; if `t.length > 2` push
`{t, i: m.index + m[0].length / 2}` (`i` is the match midpoint in code units, can be x.5; it uses the untrimmed
match). Runs of `.!?` or `\n` with no other character are skipped by the search; the `lastIndex++` guard for empty
matches is dead code. Examples: `"Mr. Smith"` gives `"Mr."` (length 3, kept) and `"Smith"`; `"…"` (U+2026) is not a
terminator; `\r` was removed before (quickExtract) so CRLF behaves like LF; other line separators (U+2028) are not
terminators.

### 4.5 `findNames(sents)` (1631-1657)
Name regex (global, case-sensitive):
`\b([A-Z][a-zA-Z’'\-]+(?:\s+(?:of\s+|de\s+|van\s+|von\s+)?[A-Z][a-zA-Z’'\-]+)*)`. For each sentence `s.t`, each
match `m` (search restarts at 0 per sentence):
1. `toks = m[1].replace(/[’']s$/, '').split(/\s+/)` (possessive only at the very end; `Capulets'` keeps its
   apostrophe).
2. `atStart = /^[\s"“‘'(—-]*$/.test(s.t.slice(0, m.index))` (only whitespace, `"`, `“`, `‘`, `'`, `(`, `—`, `-`
   before the match; note `”`/`’` are not in the class).
3. Drop leading tokens while `CAPSTOP.has(toks[0])` (exact case). If none left: skip.
4. `ph = toks.join(' ')` (whitespace normalised to single spaces). Skip if `ph.length < 2` or
   `STOPW.has(ph.toLowerCase())` (e.g. `Man`, `Time`).
5. `cnt[ph]++`. If `!atStart || toks.length > 1` then `mid[ph]++` (counted with the tokens left after step 3).
6. If `/\b(in|into|from|to|at|across|toward|reach(?:es)?|leaves?)\s+(?:the\s+)?$/i` matches the text before the
   match, `place[ph]++`.

Candidates: `Object.keys(cnt)` (first-seen order) filtered by `cnt >= 2 && (mid || 0) >= 1 && (place || 0) / cnt <
.6`. Then drop `p` when `p` ends with `s` and `p.slice(0, -1)` is in the **pre-filter** candidate list (the filter
callback reads the old array; a Python comprehension over the old list does the same; do not remove in place).

Merge: iterate candidates sorted by token count desc, then `cnt` desc (stable). For each `p`:
`core` = tokens of `p` whose lowercase is not in TITLEW. `host` = the first entity in `ents` (creation order) having
any name with any token (split on `' '`) exactly equal (case-sensitive) to a token in `core`. If host: append `p` to
`host.names`, `host.n += cnt[p]`, and if `cnt[p] > host.top` (strict) set `host.top = cnt[p]`, `host.name = p`.
Else push `{name: p, names: [p], n: cnt[p], top: cnt[p]}`. Return entities sorted by `n` desc (stable), first 10.
Consequence: `Lord Capulet` and `Lord Montague` stay apart (titles are not core), `Capulet` joins `Lord Capulet`.

### 4.6 `quickExtract(text)` (1658-1709)
1. `clean = String(text || '').replace(/\r/g, '').trim()`; `L = max(1, clean.length)` (code units).
2. `sents = sentencesOf(clean)`; `ents = findNames(sents)`.
3. `chars[i] = {id: 'c' + (i+1), name: e.name, aliases: e.names without e.name (order kept), role: i == 0 ?
   'protagonist' : i == 1 ? 'deuteragonist' : 'supporting', traits: [], motives: [], arc: ''}` (key order as
   written).
4. `nameRe` per char: `new RegExp('\\b(' + [name, ...aliases].map(escapeRegExp).join('|') + ')\\b', 'g')`,
   case-sensitive, ASCII `\b`. Alternation order is name first, then aliases (first alternative that matches at a
   position wins, not the longest). A name ending in `'` only matches when followed by a word character.
5. `MOT` (1665, flags `gi`): `\b(wants?|wanted|wishes|wished|hopes?|hoped|hoping|seeks?|sought|desires?|desired|
   longs?|longed|yearns?|yearned|plans?|planned|vows?|vowed|swears?|swore|tries|tried|trying|decides?|decided|
   resolves?|resolved|intends?|intended|needs?|needed|determined|promises?|promised|refuses?|refused)\s+((?:to|for|
   that)\s+[^.;:!?,]{3,80})`. Group 2 is the motive (greedy, up to 80 code units after the connective).
6. `lastChar = null`. For each sentence `s` (index `si`), in order:
   - `low = s.t.toLowerCase()`; `mentions` = for each char in order, every `nameRe` match in `s.t` as `{c, at:
     m.index}`; then sort by `at` (stable).
   - `ws = low.match(/[a-z’'-]+/g) || []`. `score = 0`, `seen = Set()`. For each `w` in order:
     `k = SYN[stem(w)]`; if `k` and not seen: add, `score += CUEW[k] || 0`. Independently, if `TRAITW.has(w)` (raw
     lowercase word, e.g. `hot-headed`) and there are mentions: `traitCount[charIndex(mentions[0].c)][w] += 1`
     (every occurrence counts; the trait goes to the earliest-mentioned character of the sentence).
   - If `/\b(suddenly|finally|eventually|instead|but|however|at last|in the end)\b/` matches `low`: `score += .6`.
   - `cs` = distinct char ids in mention order; `score += Math.min(3, cs.length * .8)`.
   - For each MOT match in `s.t` (original case): `who` = the last mention (sorted order) with `at < m.index`;
     `c = who ? who.c : lastChar`. If `c`: `phr = trunc(m[2].trim(), 80)`; append to `c.motives` if it has fewer than
     3 and does not already contain `phr` (exact string).
   - If there were mentions: `lastChar` = char of the last mention (persists across sentences).
   - Record `{s, si, score, cs}`.
7. Each char: `traits` = its `traitCount` entries sorted by count desc (stable: first-seen order on ties), keys
   only, first 5. `arc = 'Not assessed by quick analysis.'`.
8. Beat count `n = clamp(Math.round(len * (len < 40 ? .55 : .2)), Math.min(5, len), 24)` with `len =
   sents.length` (so 39 sentences give 21 beats, 40 give 8; 30 give 17 because 16.5 rounds up).
9. Bins `b = 0..n-1`: `lo = b / n * L`, `hi = (b + 1) / n * L`; `bin` = scored sentences with `lo <= s.i < hi` and
   `score > .4`; if any, pick the highest score (ties: earliest sentence).
10. `uniq` = picks de-duplicated by `si` (Map: first position, last value; bins are disjoint so no duplicates occur).
11. `sortedScores` = scores desc. `cut = sortedScores[max(0, ceil(uniq.length * .4) - 1)] || 0` (0 if no picks).
    `lowCut = uniq.length >= 9 ? sortedScores[sortedScores.length - floor(uniq.length / 3)] : -Infinity`.
12. Events, `uniq` sorted by `s.i` asc, `i` from 0: `pos = Math.round(p.s.i / L * 1000) / 10`; object, in this key
    order: `{id: 'e' + (i+1), pos, title: mkTitle(p.s.t), summary: trunc(p.s.t, 240), weight, fn: fnAt(pos),
    chars: p.cs, drivers: [], outcome: ''}` where `weight = score >= cut && score >= 2 ? 'major' : score <= lowCut ?
    'detail' : 'minor'`.
    - `fnAt(p)`: `<10` setup, `<22` inciting incident, `<48` rising action, `<58` midpoint, `<78` crisis, `<92`
      climax, else resolution.
    - `mkTitle(t)` (1699): remove leading `[\s"“‘'(]+`; then remove (case-insensitive) a leading
      `(then|later|meanwhile|afterwards|finally|eventually|soon|however|but|and|so|that night|the next day|in the
      end|at last)[,\s]+` (no `\b`: needs comma/whitespace right after, so "Sometimes" is kept; only one prefix is
      removed); `w = s.split(/\s+/)`; `out = w.slice(0, 6).join(' ')` minus a trailing run of `[,;:.!?"”’]`
      (not `'` or `)`); return `out.charAt(0).toUpperCase() + out.slice(1) + (w.length > 6 ? '…' : '')`.
      `charAt(0)` is one code unit (an astral first letter is not upper-cased); use `str.upper()` semantics (full
      mapping: `ß` -> `SS`), not `capitalize()`/`title()`. No length limit besides 6 words.
13. Themes: over `clean.toLowerCase().match(/[a-z’'-]+/g)`, count `k = SYN[stem(w)]` when `k` is a theme key;
    sort counts desc (stable: first-seen order), first 5, map through `tName`.
14. `top` = scored sentences sorted by score desc (stable), first 3, re-sorted by `si`; return (key order)
    `{summary: trunc(top texts joined by ' ', 500), logline: trunc(sents[0] ? sents[0].t : '', 200), themes, chars,
    events}`.

Callers: jobAnalyse (2498) for engine `quick`, after the step text `'Scanning sentences for events and names…'`
and a 20 ms yield; zero events -> job error code `empty` (2500). Then `t.engine = 'quick'`, `t.model = null`,
`t.analyzedAt = time the text was read`.

### 4.7 `quickAlign(oa, fa)` (1710-1761)
Inputs are any analyses (quick, Claude/API/Ollama via cleanAn, the sample, user-edited). Fields read:
`chars[].{id, name, aliases[], traits[], motives[]}`, `events[].{id, pos, title, summary, outcome?, chars?}`,
`themes[]`. The job passes JSON deep copies (`snap`, 2541); the function does not mutate its inputs.

1. `norm(n) = n.toLowerCase().split(/\s+/).filter(t => !TITLEW.has(t) && t !== 'the')` (an empty token from
   leading/trailing whitespace is kept). Lowercase with full Unicode semantics (astral letters too; the reference
   port's `js_lower`).
2. `charMap` (fic char id -> canon char id), fic chars in order: `ft` = set of norm tokens of name and aliases;
   `hit` = the first canon char any of whose name/alias tokens is in `ft`; if `hit` and `hit.id` is not already a
   value in `charMap`, set `charMap[fc.id] = hit.id` (no fallback to a second candidate).
3. `surf = {}` (token key -> display word, first writer wins). `toks(e, side)`:
   - Words: `` `${e.title} ${e.summary} ${e.outcome || ''}`.match(/[A-Za-z’'-]+/g) ``. For each: `lw` = lowercase;
     skip if in STOPW or `lw.length < 3`; `st = stem(lw)`; `k = SYN[st] ? '#' + SYN[st] : st`;
     `surf[k] = surf[k] || (SYN[st] || lw)`; push `k`. (Key can be `''` when the word is only apostrophes/hyphens;
     `k[0]` is then undefined: Python must use `k[:1]`, not `k[0]`.)
   - Characters: for each `c` in `e.chars || []`: `k = '@' + (side === 'o' ? c : (charMap[c] || 'f' + c))`; push;
     `surf[k] = surf[k] || (char with id c on that side ? its name : c)`.
   All canon events are tokenised before any fic event (`oT` then `fT`), which decides `surf`.
4. `df[k]` = number of events (canon and fic) whose token list contains `k`. `N = oT.length + fT.length`.
5. `vec(t)`: for each `k` in `t` (with repeats): `w = (k[0] === '#' ? 1.6 : k[0] === '@' ? 1.3 : 1) *
   Math.log(1 + N / (df[k] || 1))`; `v[k] = (v[k] || 0) + w`. `norm2(v) = Math.sqrt(sum of x*x in insertion order)
   || 1`. `cos(a, b)`: `s = 0`; for `k` in `a` (insertion order) if `b[k]` truthy `s += a[k] * b[k]`; return
   `s / norm2(a) / norm2(b)`. (2.7, 2.8, 2.9, 2.10 apply.)
6. Pairs: for each fic event `i`, each canon event `j` (nested in that order): `sim = cos(fV[i], oV[j])`,
   `comb = .82 * sim + .18 * (1 - Math.abs(fe.pos - oe.pos) / 100)`; keep if `sim >= .12 && comb >= .22`. Sort by
   `comb` desc (stable).
7. Greedy one-to-one: walk pairs; skip if fic `i` or canon `j` is used; else mark both and build the beat:
   - `shared` = distinct keys of `fT[i]` (first-occurrence order) that occur in `oT[j]`, stable-sorted by `df` asc,
     first 3, mapped to `surf`.
   - `onlyO` = distinct keys of `oT[j]` not in `fT[i]`, first 2 (no sort), mapped to `surf`; `onlyF` likewise.
   - `lethal` = `oT[j]` contains `'#die'` or `'#kill'`.
   - `rel = sim >= .4 ? 'same' : 'altered'`; if `lethal && ((NEG.test(fx) && !NEG.test(ox)) ||
     fT[i].includes('#live'))` then `'inverted'`, where `fx = `${fe.title} ${fe.summary}``, `ox` likewise (outcome
     not included), `NEG` (1732, flag `i`, no `g`) = `\b(not|never|no longer|instead|avert\w*|prevent\w*|stops?|
     stopped|spares?|spared|survives?|survived|alive|in time|rather than|refuses? to|lowers?)\b`.
   - `beats[fe.id] = {o: oe.id, rel, sim: Math.round(sim * 100) / 100, note: trunc('Shares ' + (shared.join(', ') ||
     'little wording') + (onlyO.length ? '; canon has ' + onlyO.join(', ') : '') + (onlyF.length ? '; fic has ' +
     onlyF.join(', ') : '') + '.', 160)}`. (`join` turns null/undefined into `''`.)
8. Every fic event without a beat, in event order: `beats[e.id] = {o: null, rel: 'new', sim: 0, note: ''}`. So
   `beats` key order = matched beats in pair order, then the rest in event order.
9. `omitted` = for each canon event (in order) that no beat points to: `omitted[e.id] = ''`.
10. Characters. `setOf(a) = Set(a.map(stem))`. `jac(a, b)`: both sets empty -> `.5`; else `i / (|A| + |B| - i ||
    1)`. `mot(a, b)`: both arrays empty -> `.5`; else `Math.min(1, cos(vec(a.join(' ').match(/[a-z]+/gi) || []),
    vec(b.join(' ')...)) * 1.4)` (raw words, original case, not stemmed, same `df` and `N` as the events; mostly
    `df` misses so the weight is `log(1 + N)`; 2.10 item 2 applies). For each canon char in order: `fid` = first
    `charMap` key whose value is its id; `fc` = fic char with that id.
    - No `fc`: `{o: oc.id, f: null, status: 'absent', traitSim: 0, motiveSim: 0, kept: [], lost: copy of oc.traits,
      added: [], note: ''}`.
    - Else `ts = jac(oc.traits, fc.traits)`, `ms = mot(oc.motives, fc.motives)`: `{o, f, status: (ts + ms) / 2 >=
      .55 ? 'faithful' : 'changed', traitSim: round2(ts), motiveSim: round2(ms), kept: oc.traits whose stem is in
      setOf(fc.traits), lost: the other oc.traits, added: fc.traits whose stem is not in setOf(oc.traits), note:
      ''}` with `round2(x) = Math.round(x * 100) / 100`.
    Then each fic char with no `charMap` entry: `{o: null, f: fc.id, status: 'new', traitSim: 0, motiveSim: 0,
    kept: [], lost: [], added: copy of fc.traits, note: ''}`.
11. Themes: `shared` = oa.themes in ft (order and duplicates of oa.themes kept), `dropped` = oa.themes not in ft,
    `added` = fa.themes not in ot.
12. Return, key order: `{beats, omitted, chars, charMap, themes: {shared, dropped, added}, divergence: '',
    verdict: '', engine: 'quick'}`.

Caller: alignJob (2544) for engine `quick`, step text `'Matching beats by shared words and ideas…'`, 20 ms yield;
afterwards the result is marked `stale: true` if either story's `analyzedAt` changed meanwhile (2548). The
alignment shape is the same as cleanAl's (1565-1603), so the rest of the app treats quick and LLM alignments alike.

### 4.8 `scoreFic(o, f)` (1768-1801)
`o`, `f` are stories (`{an, al, ...}`). Return `null` if `o.an`, `f.an` or `f.al` is missing, or `f.al.stale`.
`canon = o.an.events` (stored order, which is pos order; the sample's ids are not in that order, so never derive an
index from an id), `fev = f.an.events`.

1. Best relation per canon beat: for fic events in order, `b = al.beats[e.id]`; skip if `!b || !b.o || b.rel ===
   'new'`; if `!status[b.o] || RELW[b.rel] > RELW[status[b.o]]` then `status[b.o] = b.rel; best[b.o] = e.id`.
   Strict `>`: on equal relations the earliest fic beat wins. `b.o` may name an id that is not a canon beat; it
   still enters `status`/`best` (ignored below except via `div`, which only looks at canon ids).
2. Over canon in order: `w = WEIGHTW[e.weight] || 1`; `wsum += w`; `r = status[e.id]`; if `r`: `got += w * RELW[r]`,
   `counts[r]++`, else `counts.omitted++`. If `e.weight === 'major'`: `majT++`, and `majK++` if `r` is `same` or
   `altered` (inverted does not count as kept here).
3. `isNew(e)` = no beat, or `!b.o`, or `rel === 'new'`, or `b.o` is not the id of any canon event.
   `counts.new` = number of fic events that are new. (So a beat pointing at a missing canon id counts as new, though
   step 1 recorded it.)
4. Order: `idx` = canon id -> index (later duplicates win); `seq` = `idx[b.o]` for non-new fic events in fic order;
   count pairs `i < j` with `seq[i] < seq[j]` (concordant) and `>` (discordant), equal ignored. `order = seq.length <
   2 ? (seq.length ? 1 : 0) : (conc + disc ? conc / (conc + disc) : 1)`.
5. `drift` = mean of `|e.pos - canonPos[b.o]|` over non-new fic events (sequential sum in fic order), 0 if none.
6. Characters: `imp(c) = /protag|antag|deuter|love/i.test(c.role || '') ? 2 : 1` (substring: "love interest",
   "beloved" count double). For each canon char: `a` = first `al.chars` entry with `a.o === c.id`; `cw += w`; if `a &&
   a.f && a.status !== 'absent'`: `cs += w * (a.traitSim + a.motiveSim) / 2`, `ms += w * a.motiveSim`. `chars = cw ?
   cs / cw : 0`, `motives = cw ? ms / cw : 0`. (`traitSim`/`motiveSim` of `null`, from a JSON round trip of NaN, act
   as 0 in JS arithmetic; NaN in memory would make the scores NaN; see open question 4.)
7. `invention = fev.length ? counts.new / fev.length : 0`; `retention = wsum ? got / wsum : 0`;
   `overall = .4 * retention + .1 * order + .2 * motives + .15 * chars + .15 * (1 - invention)`.
8. `div`: canon sorted by `pos` (stable); first with `weight === 'major'` and `status !== 'same'`, else first with
   `status !== 'same'`, else `null`. `divRel = div ? (status[div.id] || 'omitted') : null`.
9. Return (key order) `{retention, order, drift, chars, motives, invention, overall, counts: {same, altered,
   inverted, omitted, new}, majT, majK, kept: same + altered + inverted, total: canon.length, status, best, div,
   divRel, nf: fev.length}`. `div` is the canon event object itself; `nf` is not read anywhere.

Example (sample project, scores from Node): "Wake Before Dawn" overall 0.7601362173091761, counts {same 11, altered
3, inverted 2, omitted 8, new 1}, div canon beat id `e17` = canonNum 21, divRel `inverted`.

### 4.9 `computeAll()` (1802)
`SC = {}`; for each fic in `fics()` (= `P.ficIds` mapped to stories, missing ones skipped, in `ficIds` order):
`SC[f.id] = scoreFic(orig(), f)` (null when not scorable). Python: compute per request/project change; cheap
(quadratic only in matched fic beats).

### 4.10 `canonNum(id)` (1803)
`i` = index of the canon event with that id in `orig().an.events` (or -1 if no original/analysis/match); return
`i + 1` (so 0 means "not found").

### 4.11 `verdictFor(f, s)` (1804-1809)
1. If `f.al && f.al.verdict` (non-empty): return it, even when `s` is null (stale LLM alignment still shows its
   verdict).
2. If `!s`: `''`.
3. `lvl` = `overall >= .75` 'a close retelling', `>= .5` 'a recognisable variation', `>= .3` 'a loose adaptation',
   else 'a largely new story'. Order phrase: `order >= .85` 'in canon order', `>= .6` 'mostly in canon order', else
   'heavily reordered'.
4. Exactly: `` `Reads as ${lvl}: it keeps ${s.counts.same} canon beats intact, alters ${s.counts.altered}, inverts
   ${s.counts.inverted}, drops ${s.counts.omitted} and adds ${s.counts.new}. Beats that survive stay ${order phrase}.` ``
   (British spelling "recognisable"; counts printed as integers; no plural handling: "keeps 1 canon beats").

---------------------------------------------------------------------------------------------------------------------

## 5. Data shapes (as produced here; key order as listed)

- Analysis `an` (quickExtract): `{summary: str<=500, logline: str<=200, themes: [str]<=5, chars: [{id: 'cN', name,
  aliases: [str], role: 'protagonist'|'deuteragonist'|'supporting', traits: [str]<=5, motives: [str]<=3 (each <=80),
  arc: 'Not assessed by quick analysis.'}] (<=10), events: [{id: 'eN', pos: number 0..100 one decimal, title: str,
  summary: str<=240, weight: 'major'|'minor'|'detail', fn: one of 7 functions, chars: [char ids], drivers: [],
  outcome: ''}] (<=24, sorted by pos)}`. Ids are `c1..` and `e1..` in order.
- Alignment `al` (quickAlign): `{beats: {ficEventId: {o: canonEventId|null, rel: 'same'|'altered'|'inverted'|'new',
  sim: number (2 decimals), note: str<=160}}, omitted: {canonEventId: ''}, chars: [{o, f, status:
  'faithful'|'changed'|'absent'|'new', traitSim, motiveSim (2 decimals or NaN), kept, lost, added, note: ''}],
  charMap: {ficCharId: canonCharId}, themes: {shared, dropped, added}, divergence: '', verdict: '', engine:
  'quick'}`; the job may add `stale: true`.
- Score (scoreFic): see 4.8 step 9. All ratios in [0, 1] except `drift` (0..100); counts are integers.

Invariants: every fic event has a `beats` entry after quickAlign; each canon beat is matched by at most one fic beat
in a quick alignment (user edits can later map several fic beats to one canon beat; scoreFic handles that); `omitted`
lists exactly the canon beats no beat points to; `charMap` values are distinct; `beats`/`omitted` entries refer to the
analyses passed in (ids are positional, so a re-analysis makes the alignment stale, 2504-2505).

---------------------------------------------------------------------------------------------------------------------

## 6. Related behaviour in other areas (for the Python design)

- Quick jobs do not count towards the queue's concurrency limit (2387, 2393), are never "deep" (2366), show no
  "queued" toast (2376), are not remembered as the default engine (2819, 2930), and the run dialog says "Run now"
  for them (2926). A fanfic copied from another project is compared with `quick` if it was analysed with quick
  (2846). The Python job runner should keep these rules.
- Beat edits (saveBeat 2883-2901, deleteBeat 2902-2911, fixOmitted 2868-2873) change `an.events` (re-sorted by pos)
  and `al.beats`/`al.omitted`; a user-matched beat gets `sim: .6` (or keeps the old sim if the canon beat is
  unchanged). Scores must be recomputed after every such edit; the server now does this.
- engineLabel (2249-2253) shows `quick offline analysis (approximate)` for `engine === 'quick'`, without a model.

---------------------------------------------------------------------------------------------------------------------

## 7. Page needs (from the Python server)

1. For every id in `ficIds`, in that order: the score object or `null` (not analysed, not compared, or alignment
   stale). Fields the display and exports read: `overall, retention, order, drift, chars, motives, invention,
   counts.{same, altered, inverted, omitted, new}, majT, majK, kept, total, status{canonId: rel}, best{canonId:
   ficEventId}, div, divRel` (hero 1834-1838 and tiles 1850-1856, map 1966+/2115/2138, scores tab 2174-2179, matrix
   2197-2204, characters 2214, overview 2240-2245). `div` must carry at least `id`, `title`, `pos` (the page shows
   them) or be sent as an id the page looks up in the original's events. `nf` is unused.
2. Per fic, the verdict text (`verdictFor`), including for fics whose score is null but whose alignment has a
   `verdict`.
3. The original's `an.events` in stored order (the page numbers canon beats with `canonNum` = index + 1) and each
   fic's `an` and `al` in full (beats with `o, rel, sim, note`; `omitted` notes; `chars` with `status, traitSim,
   motiveSim, kept, lost, added, note`; `themes`; `divergence`; `verdict`; `engine`; `stale`). `charMap` is stored
   but not displayed.
4. Each story's `engine`, `model`, `analyzedAt` for engineLabel; quick jobs' step texts for the queue display.
5. Fresh scores after every change: analysis or comparison finished, beat added/edited/rematched/deleted, story
   removed, original re-analysed (fics become stale -> null), project imported, another tab's edit merged.
6. Endpoints the display calls in this area: "analyse with quick" and "compare with quick" (queue them like other
   engines; they complete almost at once), and beat edit/delete (the server applies the edit, runs fixOmitted, and
   returns the new project state with scores).
7. Labels stay in the page: `WLBL`, `REL` (labels/verbs/colours), `CST`, and the "How the scores are worked out" text
   (must match RELW/WEIGHTW/overall weights).
8. NaN never crosses the wire: send `null` (the page's `pct` already treats null and NaN as 0%).

---------------------------------------------------------------------------------------------------------------------

## 8. Edge cases and invariants to keep

- Empty or whitespace-only text: no sentences, `n = 0`, no events (job fails with `empty`); themes `[]`, summary
  and logline `''`.
- 1-4 sentences: `n = len` bins over character positions (some bins can be empty).
- A sentence must score `> .4` to become a beat: one cue word (except `family`/`feud`), one named character (0.8),
  or nothing else counts; `.6` alone (connective) also qualifies.
- Major needs `score >= cut` and `score >= 2` (for example a cue word plus a named character, or three characters
  in one sentence); `detail` happens only when there are at least 9 beats.
- `findNames` ignores single-letter capitals (regex needs 2+ letters) and drops names mostly seen after place
  prepositions (`place / cnt >= .6`), e.g. "Verona", "Mantua".
- quickAlign on analyses whose chars lack `aliases`, `traits`, `motives` or whose `themes` is missing throws in JS
  (`TypeError`), so the job fails. All producers set them; imported project files are not validated (hydrate 816-821
  only fixes text, author, hidden, ficIds).
- Ids: `beats`, `omitted`, `status`, `best` are keyed by event ids. Integer-like ids (`"7"`) would reorder JS object
  keys (numeric keys first); the app never creates them (`eN`, `e` + random, `cN`).
- Duplicate event ids are not produced; with duplicates the JS overwrites (`beats[fe.id]`, `idx`, `opos` later
  wins) and the dict port does the same.
- `snap` (JSON deep copy) is applied to analyses before quickAlign; any NaN in them would become null first.

---------------------------------------------------------------------------------------------------------------------

## 9. Verification done for this spec

- Harness: 73 texts (60 random adversarial ones from `gen.py` seed 1: names, possessives, titles, place
  prepositions, motive verbs, cue words, trait words, all SYNG words, CRLF, U+00A0/U+2009/U+FEFF/U+0085/U+001C,
  emoji and astral letters, `İ`, `K`, `constructor`/`toString`/`valueOf`, `---`, `’’’`, 0-130 sentences; edge texts;
  the four sample-project texts), 91 alignments (quick vs quick, sample LLM-shaped analyses vs each other and vs
  quick), 186 score cases (each alignment as is and with random user-style edits: rematches, ids of missing beats,
  deleted beats, odd weights and roles, stale flags; plus the sample project's own alignments and a no-original case).
- `quickscore_ref.py` matched Node on all of them (350 outputs) and on four more seeds (`gen.py 2..5`, 80 texts each:
  442, 454, 433, 445 outputs), and matched all 3217 unrounded similarity pairs bit for bit.
- Mutation checks on seed 1 (how many outputs or raw values a naive Python choice breaks): Python `\s`/`strip()` 42
  outputs; no UTF-16 emulation 45; no `re.ASCII` 15; Python `min` 15; `math.log` 882 raw pairs; `sum()` 1748 raw
  pairs; `s / (n2a * n2b)` 1109 raw pairs; Python `round()` changes the beat count of any 30-sentence text.
- Golden checks the port's test suite should keep: run `node quickscore_harness/run_js.mjs cases.json golden.json`
  against the current index.html and compare with the Python module (adapt `cmp.py`); compare integral-float and NaN
  serialisation separately (cmp.py compares parsed values).

---------------------------------------------------------------------------------------------------------------------

## 10. Open questions (for the design step)

1. JS prototype quirks (2.10): keep them for exact parity (cheap; the reference port does) or fix them (a word
   "constructor" would then give a normal token, and motives containing `constructor`/`toString`/`valueOf`/... a
   real similarity instead of NaN). Fixing changes output for those inputs only. Recommendation: keep, so golden
   parity tests stay simple, and note it in the code.
2. Lone surrogates in output (2.1): keep (JS parity; needs `ensure_ascii=True` JSON or `surrogatepass` when
   writing files) or repair at the cut point (deviation)?
3. `Math.log` reference (2.7): the reference is V8/SpiderMonkey fdlibm. Confirm Node/V8 parity is the target.
4. NaN `motiveSim`: in the browser it is NaN in IndexedDB (scores then become NaN and show as 0%), but `null` after
   a JSON export/import (scores treat it as 0). Python stores JSON files, so `null` and "null acts as 0" is the
   natural behaviour; confirm that this deviation from the in-browser NaN path is acceptable.
5. Malformed analyses/alignments (imported files, hand-edited JSON): JS either throws (missing arrays), prints
   `undefined` into token text, or produces NaN scores (unknown `rel`, unknown weight works as 1). Decide whether the
   Python server validates/normalises on import (recommended: run imported analyses through the same normaliser as
   LLM output, and alignments through a cleanAl-like check) or fails the job with a named error code.
6. `div` in the score payload: send the canon event (`id`, `title`, `pos`) or only its id?
7. Number serialisation: write integral floats as ints (`4`, not `4.0`) so project files and exports match the JS
   byte for byte? (Values are identical either way after parsing.)
