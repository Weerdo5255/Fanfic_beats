# Canon Beat Mapper

A tool for comparing fan fiction with its original story by **plot beats and ideas**, not by wording.

Paste or load an original text (or a summary) and any number of fanfics. The program pulls out major and minor events, story structure, characters, their motivations and traits, then lines every fanfic up against the original:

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
- **Comparison report.** Export → Comparison report (or Report bundle) writes one HTML file with graphs and plain-language summaries of how each fanfic differs from the original and from the others; the bundle adds each graph as SVG and the numbers as CSV.
- **Analysis engines.** The Claude API, a local (or remote) Ollama model, or the quick offline engine.
- **Job queue.** Line up as many analyses as you like and keep working while slow models run.
- **Zoom.** Zoom the timeline in to bring out minor beats and small details, out to see only the major turns.

The *quick offline* engine matches by keywords and similarity. It's approximate, so treat its matches as a starting point.

The page opens with an example project: *Romeo and Juliet* compared with three short fanfic summaries. The fanfics and their analyses in the example are hand-written samples, not output from the tool. Edit it and your edits become a new project of your own.

## Running it

Canon Beat Mapper is a small Python program that runs on your computer and serves the page to your browser. It keeps your projects in a folder on disk and runs the analyses itself, so they carry on while the page is closed.

You need Python 3.10 or newer. In the Canon Beat Mapper folder, make a virtual environment for it (where there is no `python` command, as on macOS and on Debian or Ubuntu, type `python3` here; once the environment is active, `python` works everywhere):

```bash
python -m venv .venv
```

```bash
. .venv/bin/activate        # Windows: .venv\Scripts\activate
```

```bash
pip install -r requirements.txt
```

The `anthropic` package in `requirements.txt` is needed only for the Claude API engine; everything else uses the Python standard library. (`pip install -e .` installs the program as a package instead, with a `canon-beat-mapper` command; add `.[api]` for the Claude API engine.)

```bash
cp .env.example .env
```

```bash
python -m canon_beat_mapper
```

Then open the address it prints (normally http://127.0.0.1:8787/) and choose **Engines…** (on the Sources tab or in the Jobs panel) to set things up. Whatever you save there is written to `.env`. You can also edit `.env` by hand: the program re-reads it when it changes. Variables already set in your shell override the file, except `HOST` and `PORT`, which come only from `.env` (or `--host` and `--port`).

Press Ctrl+C to stop it. Running jobs are put back in the queue and start again the next time.

The environment is active only in the terminal where you activated it. To start the program again in a new terminal, activate it first (`. .venv/bin/activate`, Windows `.venv\Scripts\activate`), or start it with the environment's own Python:

```bash
.venv/bin/python -m canon_beat_mapper        # Windows: .venv\Scripts\python -m canon_beat_mapper
```

Started with another Python, the program still runs, but without the `anthropic` package, so the Claude API engine is not available.

The program listens on 127.0.0.1 only, and API keys stay in `.env` on your machine: the page never receives them, only the last four characters as a reminder. Anyone who can reach the program can spend your key, so keep `HOST=127.0.0.1` unless you know who can reach the address you choose.

Open the page in one or two tabs at most. Each tab keeps a connection open to the program for live updates, and browsers allow only about six connections to one address, so many open tabs can stall each other.

### Options

```
python -m canon_beat_mapper [command] [options]
```

| Command | What it does |
|---|---|
| `serve` (the default) | Start the program and serve the page. `--port <n>`, `--host <addr>`, `--open` (open the page in your browser once it runs). |
| `list` | List the projects in the data folder, newest first. |
| `export PROJECT --format svg\|html\|md\|csv\|json\|report\|reportzip` | Write one export of a project. `PROJECT` is a project id, `example`, or a project name. `--zoom <z>` sets the map zoom of svg and html exports; `-o <file>` picks the file (`-o -` writes to standard output). |
| `import FILE...` | Add project files (as **Save file** writes them) to the data folder. Stop the program first, or use **Open file** on the page while it runs. |

Every command takes `--env <path>` (the settings file; default `.env` in the current folder) and `--data <dir>` (the data folder, below). `python -m canon_beat_mapper <command> --help` shows the details.

### Where projects are kept

Projects, the job queue and your engine choices are files in the **data folder**: `--data <dir>` if you give it, else `CBM_DATA_DIR` from `.env` (relative to the folder of `.env`), else a `data` folder next to `.env`.

```
data/
  projects/<id>.json    one file per project, in the project file format below
  jobs.json             the job queue
  prefs.json            default engine and models, queue pause and how many jobs run at once
  .lock                 held while the program runs
```

Only one copy of the program can use a data folder at a time; a second one stops with a message saying so. To back up your projects, copy the `data` folder (ideally with the program stopped), or use **Save file** on the page for one project.

### Coming from the browser version

The earlier version kept projects in the browser (IndexedDB). The first time you open the new page in the same browser, it offers to import them: choose **Import them**. The browser keeps that data per address, so open the page at the address you used before: `http://localhost:8787` and `http://127.0.0.1:8787` count as different addresses. If the offer doesn't appear, open the old version, use **Save file** for each project, then **Open file** them here (or `python -m canon_beat_mapper import *.json` with the program stopped). Your engine choices and queue settings come across too. Jobs that were waiting in the old queue do not; start them again.

### The claude.ai artifact

The page needs this program, so it no longer works on its own as a claude.ai artifact or as an `index.html` opened directly from disk; opened that way, it shows how to start the program. The artifact on claude.ai stays the earlier browser-only version, which analyses with Claude on the viewer's own account and keeps projects in the viewer's claude.ai storage.

### Claude API

The easiest way to sign in is from a terminal on the same machine, with no key to copy:

```bash
ant auth login
```

This opens a browser to sign in with a Claude Console account (separate from a claude.ai account), and the program picks it up. If you'd rather use an API key, create one in the Claude Console and paste it into **Engines…** (or set `ANTHROPIC_API_KEY` in `.env`).

If you run that command from inside Claude Code and Claude Code warns that its own `/login` is expiring or has ended, run `/login` there first. Otherwise Claude Code may switch to the Console sign-in and bill your conversations to that Console organization.

Default model: `claude-opus-5-5` at effort `high`. A **deep read** raises the effort one step. Long texts are read in parts and the parts are merged.

Without the `anthropic` package the program still runs, with Ollama and the quick engine; it prints how to install the package.

### Ollama

Install Ollama from ollama.com and pull a model, for example:

```bash
ollama pull llama3.1:8b
```

Then pick the model in **Engines…** (or set `OLLAMA_MODEL`). Things worth knowing:

- **Context size** (`OLLAMA_NUM_CTX`, default 16384 tokens) sets how much text fits in one request. The program splits long stories and long comparisons into pieces that fit, but a bigger context reads more of the story at once and gives better matches. It also takes more memory.
- **Bigger models match beats better.** Small models sometimes return invalid replies; the program retries once and then reports the error on the job.
- **Ollama elsewhere.** Set `OLLAMA_HOST` to another machine's address. For Ollama behind an auth proxy, set `OLLAMA_API_KEY`.
- **Requests at once.** `OLLAMA_CONCURRENCY` should stay at 1 unless your Ollama is set to run requests in parallel.

To try the page without a real model, the repository includes a fake Ollama that answers with canned beats:

```bash
python -m tests.mocks.mock_ollama --port 11434 --delay 50
```

## The analysis queue

Every analysis and comparison is a job in a queue, so you can add an original and several fanfics in a row and leave a slow model to work through them. Open **Jobs** to see each job's progress and to stop, retry, reorder or pause jobs.

- The original is read first. Each fanfic is then read and compared with it automatically. **Compare again** re-runs only the comparison.
- Jobs keep running while you switch to another project. Results go into the project they were started from.
- The program runs the queue, and every open tab shows it. Jobs carry on with the page closed; if the program stops, they resume from the last finished step the next time it starts.
- When a model is busy or the connection drops, the job waits and tries again after 30 seconds, 2 minutes and 5 minutes before giving up.

## Zooming the timeline

Use the **−** and **+** buttons or the slider above the map. You can also hold Ctrl (⌘ on a Mac) and scroll over the map, pinch on a touchscreen, or press **+**, **−** and **0** (back to fit).

- **Below 100%:** major beats only.
- **100%:** major and minor beats.
- **200% and up:** every beat, down to small details.

Small notches on a line mark beats hidden at the current zoom. Click a notch, or follow a link to a beat in the beat details, and the map zooms in far enough to show it. Drag the map to move along it; the lane names stay pinned at the left.

## The comparison report

**Export → Comparison report** saves one HTML file that shows how each fanfic differs from the original and from the other fanfics, in graphs and plain sentences: the scores, what happens to each canon beat, timing and order, how close the matched beats stay, characters, themes, and how alike the fanfics are. Every graph has its numbers in a table under it. The file needs no internet connection, follows your light or dark mode and prints to PDF (a table too wide for the page prints on landscape pages).

**Export → Report bundle** saves a ZIP with the same report, a Markdown summary, each graph as an SVG image and the numbers behind each graph as CSV files for spreadsheets.

The report covers every fanfic and every beat, whatever the zoom and whichever lanes are switched on. Fanfics that are not compared yet are listed, but only compared fanfics appear in the graphs after the scores. From the command line: `python -m canon_beat_mapper export example --format report` (or `--format reportzip`).

## Tests

```bash
pip install pytest
```

```bash
python -m pytest
```

The tests run the program against a fake Claude API and a fake Ollama, so they need no key, no model and no network. The browser tests (marked `browser`) also need Playwright (`pip install playwright`, then `playwright install chromium`) and are skipped without it.

The program is tested on Linux. Windows is best effort: there is no SIGTERM there (use Ctrl+C), and file locking and file replacement work differently.

## Project file format

**Save file** / **Export → Project file** writes JSON:

```json
{ "format": "canon-beat-mapper", "version": 1, "exported": "<ISO time>", "project": { ... } }
```

The files in `data/projects/` use the same format, with a revision number added.
