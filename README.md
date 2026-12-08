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
- **Exports.** Timeline as PNG or SVG (at the current zoom); full report as HTML or Markdown; beat matrix as CSV; the project as a JSON file that **Open file** reads back in.
- **Analysis engines.** The Claude API or a local Ollama model through the small local server, Claude itself when the page is a claude.ai artifact, or the quick offline engine anywhere.
- **Job queue.** Line up as many analyses as you like and keep working while slow models run.
- **Zoom.** Zoom the timeline in to bring out minor beats and small details, out to see only the major turns.

## Running it

The app is one self-contained file, `index.html`, plus an optional local server (`server.mjs`) that lets it use the Claude API or Ollama.

| How you open it | Analysis engines | Where projects are kept |
|---|---|---|
| **Local server** (`npm start`, then http://localhost:8787) | Claude API, Ollama, quick offline | This browser's IndexedDB |
| **Claude artifact** on claude.ai | Claude (on the viewer's own account, after a one-time permission prompt), quick offline | The viewer's claude.ai account |
| **`index.html` opened directly** | Quick offline only | This browser's IndexedDB |

The *quick offline* engine matches by keywords and similarity. It's approximate, so treat its matches as a starting point. Projects in IndexedDB stay in that one browser: use **Save file** to keep a copy.

The page opens with an example project: *Romeo and Juliet* compared with three short fanfic summaries. The fanfics and their analyses in the example are hand-written samples, not output from the tool.

### The local server

You need Node.js 20 or newer.

```bash
npm install
```

```bash
cp .env.example .env
```

```bash
npm start
```

Then open http://localhost:8787 and choose **Engines…** (on the Sources tab or in the Jobs panel) to set things up. Whatever you save there is written to `.env`. You can also edit `.env` by hand: the server re-reads it when it changes. Variables already set in your shell override the file, except `HOST` and `PORT`, which come only from `.env` (or `npm start -- --port 8790`).

The server listens on 127.0.0.1 only, and API keys stay in `.env` on your machine: the page never receives them, only the last four characters as a reminder. Anyone who can reach the server can spend your key, so keep `HOST=127.0.0.1` unless you know who can reach the address you choose.

Options: `node server.mjs --port 8788 --host 127.0.0.1 --env /path/to/other.env`.

### Claude API

The easiest way to sign in is from a terminal on the same machine, with no key to copy:

```bash
ant auth login
```

This opens a browser to sign in with a Claude Console account (separate from a claude.ai account), and the server picks it up. If you'd rather use an API key, create one in the Claude Console and paste it into **Engines…** (or set `ANTHROPIC_API_KEY` in `.env`).

If you run that command from inside Claude Code and Claude Code warns that its own `/login` is expiring or has ended, run `/login` there first. Otherwise Claude Code may switch to the Console sign-in and bill your conversations to that Console organization.

Default model: `claude-opus-5-5` at effort `high`. A **deep read** raises the effort one step. Long texts are read in parts and the parts are merged.

### Ollama

Install Ollama from ollama.com and pull a model, for example:

```bash
ollama pull llama3.1:8b
```

Then pick the model in **Engines…** (or set `OLLAMA_MODEL`). Things worth knowing:

- **Context size** (`OLLAMA_NUM_CTX`, default 16384 tokens) sets how much text fits in one request. The app splits long stories and long comparisons into pieces that fit, but a bigger context reads more of the story at once and gives better matches. It also takes more memory.
- **Bigger models match beats better.** Small models sometimes return invalid replies; the app retries once and then reports the error on the job.
- **Ollama elsewhere.** Set `OLLAMA_HOST` to another machine's address. For Ollama behind an auth proxy, set `OLLAMA_API_KEY`.
- **Requests at once.** `OLLAMA_CONCURRENCY` should stay at 1 unless your Ollama is set to run requests in parallel.

To try the page without a real model, the repository includes a fake Ollama that answers with canned beats:

```bash
node test/mock-ollama.mjs --port 11434 --delay 50
```

## The analysis queue

Every analysis and comparison is a job in a queue, so you can add an original and several fanfics in a row and leave a slow model to work through them. Open **Jobs** to see each job's progress and to stop, retry, reorder or pause jobs.

- The original is read first. Each fanfic is then read and compared with it automatically. **Compare again** re-runs only the comparison.
- Jobs keep running while you switch to another project. Results go into the project they were started from.
- The queue is kept in the browser. If you reload or close the page, it resumes from the last finished step the next time the page is open. With several tabs open, one tab runs the queue and the others show it.
- When a model is busy or the connection drops, the job waits and tries again after 30 seconds, 2 minutes and 5 minutes before giving up.

## Zooming the timeline

Use the **−** and **+** buttons or the slider above the map. You can also hold Ctrl (⌘ on a Mac) and scroll over the map, pinch on a touchscreen, or press **+**, **−** and **0** (back to fit).

- **Below 100%:** major beats only.
- **100%:** major and minor beats.
- **200% and up:** every beat, down to small details.

Small notches on a line mark beats hidden at the current zoom. Click a notch, or follow a link to a beat in the beat details, and the map zooms in far enough to show it. Drag the map to move along it; the lane names stay pinned at the left.

## Tests

```bash
npm test
```

The tests run the server against a fake Claude API and a fake Ollama, so they need no key and no model.

## Project file format

**Save file** / **Export → Project file** writes JSON:

```json
{ "format": "canon-beat-mapper", "version": 1, "exported": "<ISO time>", "project": { ... } }
```
