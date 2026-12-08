# Canon Beat Mapper

A single-page tool for comparing fan fiction with its original story by **plot beats and ideas**, not by wording.

Paste or load an original text (or a summary) and any number of fanfics. The page pulls out major and minor events, story structure, characters, their motivations and traits, then lines every fanfic up against the original:

- **Same**: the fic keeps the beat.
- **Altered**: the beat happens differently.
- **Inverted**: the beat's outcome or meaning is reversed.
- **New**: the fic adds a beat the original doesn't have.
- **Dropped**: an original beat is missing from the fic.

## What's in it

- **Transit-map timeline.** The original runs as the trunk line; each fanfic gets its own lane, with links back to the original beat it matches (solid for same, dashed for altered, dotted for inverted). Click any beat to compare both versions or to fix a match by hand.
- **Analysis tabs.** Per-fic similarity scores, a beat-by-fic matrix, character comparisons (motivations and traits kept, changed or flipped), a written analysis and the source texts.
- **Projects.** Keep several comparison projects, add fanfics to any of them at any time, copy a fanfic between projects, undo edits.
- **Exports.** Timeline as PNG or SVG; full report as HTML or Markdown; beat matrix as CSV; the project as a JSON file that **Open file** reads back in.

## Running it

It's one self-contained file: `index.html`.

- **As a Claude artifact (full features).** Published on claude.ai, the page uses Claude to read the stories and match beats (on the viewer's own account, after a one-time permission prompt) and saves projects to the viewer's account.
- **Opened locally in a browser.** Everything else works, but analysis falls back to the *quick offline* engine (keyword and similarity matching, approximate; treat its matches as a starting point) and projects are kept in the browser's IndexedDB. Use **Save file** to keep a copy.

The page opens with an example project: *Romeo and Juliet* compared with three short fanfic summaries. The fanfics and their analyses in the example are hand-written samples, not output from the tool.

## Project file format

**Save file** / **Export → Project file** writes JSON:

```json
{ "format": "canon-beat-mapper", "version": 1, "exported": "<ISO time>", "project": { ... } }
```
