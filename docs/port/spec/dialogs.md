# Spec: toast, tooltip, dialogs, engine pickers, story/beat/run dialogs, engine settings

Source: `/home/user/fanfic_fix2/index.html` (lines 2719-3045, plus the dialog markup 338-456 and the event wiring
3203-3238 / 3289-3334 that drives these functions). Server contract: `/home/user/fanfic_fix2/server.mjs`
(`/api/config` 996-1003, `/api/models` 983-994, `/api/test` 964-981, `/api/settings` 892-962, `configPayload` 831-852).
All line numbers refer to those files.

Classification key: **python** (logic moves to Python), **page** (display/interaction code that stays in the page JS),
**both** (needed on both sides; the side named is the source of truth), **drop** (not needed in the Python version; what it
did and what replaces it is stated).

Related specs (same folder): `core.md` (rid, nowIso, trunc, wordCount, FNS, REL, WLBL, example project, materialize,
undo), `storage.md` (project record, merge), `tabs.md` (Sources tab buttons that open these dialogs), `map.md` (map keys
`data-k`, `revealSel`), `llm.md` (engines, `engState`, `defEng`, `/api/*` server port). This spec does not repeat their
definitions; it names them.

---------------------------------------------------------------------------------------------------------------------

## 0. Summary

* Everything in this area is UI except **five mutations and one reader**: `submitStory` (create project / add fanfic /
  edit story), `copyFromOther` (copy a fanfic between projects), `saveBeat` / `deleteBeat` (+ `fixOmitted`), and
  `readFile` (HTML/text file to plain text). Those become Python operations (section 5) with the exact data rules below.
* The page keeps the dialogs, form reading, client-side checks (for fast feedback), the toast and the tooltip. Python
  repeats every check (it is the source of truth) and returns an error `code` plus the exact user-facing `message` the
  page toasts today.
* The beat dialog's staleness guard (`beatDlgStale`) must become a **precondition token** sent with beat edits (section
  5.5). This is the only place in this area where cross-tab safety depends on more than "apply the op to the latest copy".
* The engine-settings dialog keeps talking to `/api/config`, `/api/models`, `/api/test`, `/api/settings` with the same
  request/response shapes; the Python server must answer them identically (section 7). The claude.ai parts (the "Claude on
  claude.ai" fieldset, engine `claude`, `aiState`, `window.claude` checks) are dropped.
* The remembered default engine/model (`cbm:engine`, `cbm:model:<eng>` in localStorage) is written from two dialogs here;
  where it lives in Python is an open question (section 12); the recommendation is a Python prefs file exposed through
  `/api/config` and written by the enqueue call (`remember: true`).

---------------------------------------------------------------------------------------------------------------------

## 1. Inventory and classification (every top-level name in 2719-3045)

| Name | Lines | Class | Notes |
|---|---|---|---|
| `toastT` | 2720 | page | Timer handle of the toast. |
| `toast(msg, err)` | 2721 | page | Shows `#toast` for 2800 ms (normal) or 6500 ms (`err` truthy, class `toast err`). Python returns messages; the page shows them. |
| `tipFor(k)` | 2722-2728 | page | Hover tooltip HTML for a map beat key. Needs project data (section 9). |
| `confirmBox(title, msg, yes='Confirm')` | 2731-2733 | page | Promise<boolean> around `#dlgConfirm`. |
| `setDsTab(which)` | 2734-2739 | page | Story dialog tabs `paste` / `other`. |
| `loadOtherList()` | 2740-2745 | page | Renders the "From another project" list; data from Python (`GET other fanfics`). |
| `fillEngSel(sel, cur)` | 2747-2750 | page | Engine `<select>`; needs engine states from Python. Drop the `claude` option. |
| `fillModelSel(sel, eng, cur)` | 2751-2765 | page | Model `<select>`; needs model lists + server default model. Drop the `claude` text. |
| `engNoteText(eng)` | 2766-2775 | page | Explanatory text per engine. Drop the `claude` entry; reword `api` (no "local server" separate from the app, see 7.7). |
| `updEngineUi()` | 2776-2782 | page | Refreshes the story dialog's engine controls. |
| `openStoryDlg(mode, sid)` | 2783-2797 | page | Opens the story dialog in `addfic` / `newproject` / `edit` mode. |
| `updWc` | 2798 | page | Live word counter (uses `wordCount`, both, core.md 2.5). |
| `readFile(file)` | 2799-2808 | python | File bytes -> text; HTML converted to text. Page uploads the file (section 8). |
| `loadIntoText(file)` | 2809-2813 | both (Python source of truth for format rules) | Rejects .doc/.docx/.pdf/.epub, reads, fills text, derives a title. Page keeps the "fill title only if empty" UI. |
| `submitStory(analyseNow)` | 2814-2836 | both (Python source of truth) | Page: reads form, quick checks, closes dialog. Python: ops `create_project`, `add_fanfic`, `edit_story`, then enqueue. |
| `copyFromOther(i)` | 2837-2847 | python | Op `copy_fanfic`; then a compare job. Page only triggers and toasts. |
| `openBeatDlg(sid, eid, pos)` | 2848-2867 | page | Fills the beat dialog; records the precondition token. |
| `fixOmitted(p, f)` | 2868-2873 | python | Rebuilds `f.al.omitted` after a beat edit. |
| `beatDlgStale()` | 2874-2882 | both (Python source of truth) | Page: close + toast on `stale`. Python: precondition check (5.5). |
| `saveBeat()` | 2883-2901 | python | Op `save_beat` (page reads form, closes dialog, selects the returned beat id). |
| `deleteBeat()` | 2902-2911 | python | Op `delete_beat`. |
| `openRunDlg(kind, sid)` | 2914-2925 | page | Run-options dialog. |
| `updRunUi()` | 2926 | page | Refresh run dialog controls. |
| `runFromDlg()` | 2927-2933 | page | Reads run dialog; calls Python enqueue with `remember`. |
| `EFFORTS` | 2936 | both (Python source of truth; identical list in server.mjs 36) | `['low','medium','high','xhigh','max']`. |
| `engShown` | 2937 | page | The config the engine form was filled from (diff base for `engChanges`). |
| `openEngDlg()` | 2938-2950 | page | Opens engine settings, re-probes. |
| `stLine(ok, txt)` | 2951 | page | Status dot + text HTML. |
| `renderEngBody()` | 2952-2987 | page | Builds the engine settings form. Drop the claude.ai fieldset; reword server-off help. |
| `updEngLists()` | 2988-2991 | page | Fills `<datalist>`s of model ids. |
| `updEngStatus()` | 2992-3003 | page | Status lines + `.env` file note. |
| `engChanges()` | 3004-3017 | page | Diff of the form against `engShown` -> `/api/settings` body or `null`. |
| `saveEngines(quiet)` | 3018-3033 | page | POST `/api/settings`. |
| `testEngine(provider)` | 3034-3045 | page | Save if changed, then POST `/api/test`. |

Counts: python 5, page 25, both 4, drop 0 (no whole function is dropped; the dropped claude.ai branches inside
`fillModelSel`, `engNoteText`, `renderEngBody`, `openEngDlg` are listed in section 11).

Helpers used here, defined elsewhere: `$`, `$$`, `esc`, `rid`, `clamp`, `wordCount`, `nowIso`, `trunc`, `lsSet`/`lsGet`,
`FNS`, `REL`, `WLBL`, `canonNum`, `orig`, `fics`, `mutate`, `materialize`, `flushSave`, `queueSave`, `render`, `renderTab`,
`revealSel`, `enqueue`, `otherFics`, `fetchStory`, `ENG`, `engState`, `engUsable`, `defEng`, `defModel`, `srvDefModel`,
`isSrvEng`, `sameModel`, `modelList`, `probeServer`, `srvFetch`, `SRV`, `aiState`, `ui`.

---------------------------------------------------------------------------------------------------------------------

## 2. Markup (338-456) - page; field limits and defaults the port must keep

`#toast` (338, `role="status"`), `#tip` (339).

### 2.1 `#dlgStory` / form `#fStory` (341-373)
| Id | Element | Limits / defaults |
|---|---|---|
| `dsTitle` | h2 | set per mode |
| header Close | `button value="cancel" type="submit" formnovalidate` | closes |
| `dsTabs` | two `.tab` buttons `data-dt="paste"` ("Paste or load text"), `data-dt="other"` ("From another project") | shown only in `addfic` mode |
| `dsPaste` | panel | |
| `dsNameRow` / `dsName` | text, `maxlength=90`, placeholder `e.g. My canon vs. three AUs` | shown only in `newproject` |
| `dsTitleLbl` / `dsStoryTitle` | text, `maxlength=120`, `required` | label "Fanfic title" or "Original title" |
| `dsAuthor` | text, `maxlength=80` | hint "optional" |
| `dsText` | textarea | hint "paste the story, a chapter, or a plot summary. Drop a .txt, .md or .html file here too." |
| `dsLoad` / `dsFile` | button + hidden `input type=file accept=".txt,.md,.markdown,.html,.htm,text/plain,text/html,text/markdown"` | |
| `dsWc` | span | "0 words" |
| `dsEngSel`, `dsModel` | selects | |
| `dsDeep` | checkbox | "Deep read: more beats, down to small details (slower)" |
| `dsEngNote` | p.note | |
| `dsOther` / `dsOtherList` | panel + list | lede: "Copy a fanfic, with its text and beat analysis, from another of your projects. It is then compared with this project's original." |
| footer | Cancel (`value=cancel`), `dsSave`, `dsGo` (primary) | labels set per mode |

### 2.2 `#dlgBeat` / form `#fBeat` (375-398)
| Id | Element | Limits / defaults |
|---|---|---|
| `dbTitle` | h2 | |
| `dbLabel` | text `maxlength=70 required` | |
| `dbSum` | textarea `maxlength=400` | |
| `dbWeight` | select: `major` "Major beat", `minor` "Minor beat", `detail` "Small detail" | |
| `dbFn` | select (filled from `FNS`) | |
| `dbPos` / `dbPosOut` | `input type=range min=0 max=100 step=1` / span "50%" | integer 0..100 |
| `dbMatchBox` / `dbMatch` | select "Matches canon beat" | |
| `dbRel` | select: `same` "Same beat", `altered` "Altered", `inverted` "Inverted" | |
| `dbNoteRow` / `dbNote` | text `maxlength=160` "Note on the difference" | |
| footer | `dbDel` (danger, "Delete beat"), Cancel, `dbOk` ("Save beat") | |

### 2.3 `#dlgConfirm` (400-406)
`dcTitle` (default "Are you sure?"), `dcMsg`, buttons Cancel (`value="no"`), `dcYes` (`value="yes"`, default "Confirm").

### 2.4 `#dlgRun` / form `#fRun` (425-440)
`drTitle`, `drLede`, `drEng`, `drModel`, `drDeepRow`/`drDeep` (same deep text), `drRemember` (checked, "Use this engine by
default"), `drNote`, footer: "Engine settings…" (`data-act="engines"`), Cancel, `drGo` ("Add to queue").

### 2.5 `#dlgEng` / form `#fEng autocomplete=off` (442-448)
h2 "Analysis engines", `engBody` (filled by `renderEngBody`), footer `engMsg` (`role=status`), Close, `engSave`
("Save to .env").

### 2.6 Browser form behaviours the Python ops must reproduce (easy to lose)
* `<input type=text>` value sanitization **removes LF and CR** from the value: titles, author, project name, beat label
  and beat note can never contain line breaks. Python ops must strip `\r` and `\n` from these fields
  (`re.sub(r'[\r\n]', '', v)`) before trimming.
* `<textarea>.value` returns the text with **CRLF and lone CR normalized to LF**: story text and beat summary from the
  dialogs never contain `\r`. Python ops must normalize `text.replace('\r\n', '\n').replace('\r', '\n')` for `text` and
  `summary` (matters when the text comes from a file or a non-browser client).
* `maxlength` limits only typing; values set by script (the title derived from a file name, 2812) can be longer. Python may
  enforce the same limits as a defence (truncate or reject): name 90, title 120, author 80, beat label 70, summary 400,
  note 160. Today nothing enforces them on save; enforcing is a deliberate change (open question 12.4).

---------------------------------------------------------------------------------------------------------------------

## 3. Event wiring that drives this area

| Line | Trigger | Action |
|---|---|---|
| 3213 | click `[data-dt]` | `setDsTab(dataset.dt)` |
| 3214 | click `[data-copy]` | `preventDefault()` (the button sits inside a `<label>` with a radio), `copyFromOther(Number(i))` |
| 3217 | click `[data-etest]` | `testEngine('anthropic'|'ollama')` |
| 3218 | click `#engRetry` | disable, text "Checking…", `await probeServer(true)`, `renderEngBody()`, `render()` |
| 3221 | `data-act="addfic"` | if there is an original: `openStoryDlg('addfic')` |
| 3223 | `data-act="runopts"` | `openRunDlg(dataset.kind || 'analyse', sid)` (only `analyse` is ever rendered, tabs.md; `compare` mode is unreachable today) |
| 3231 | `data-act="engines"` | `openEngDlg()` (from Sources tab, jobs panel 333, story-dialog note 2781, run dialog 438) |
| 3233 | `data-act="edittext"` | `openStoryDlg('edit', sid)` |
| 3234 | `data-act="removefic"` | `confirmBox('Remove this fanfic?', '“<title>” and its analysis will be removed from this project. You can undo straight after.', 'Remove')`; then op `remove_fanfic` (tabs.md / core.md 6.2) |
| 3236 | `data-act="editbeat"` | `openBeatDlg(sid, dataset.eid)` |
| 3237 | `data-act="addbeat"` | `openBeatDlg(sid, null, dataset.pos)` (pos is always the selected beat's `pos`, 2145/2157) |
| 3279 | pointermove over `[data-k]` (not touch) | `#tip.innerHTML = tipFor(k)`, placed at cursor +14/+16 px, flipped left/up when it would leave the viewport (8 px margin) |
| 3289 | `#bNew` | `openStoryDlg('newproject')` |
| 3290 | `#bAddFic` | `openStoryDlg('addfic')` (no original check here) |
| 3308 | `#dsEngSel` change | remove `data-auto`; `fillModelSel(dsModel, value, defModel(value))`; `updEngineUi()` |
| 3309 | `#drEng` change | `fillModelSel(drModel, value, defModel(value))`; `updRunUi()` |
| 3310-3311 | `#drGo` click, `#fRun` submit (not cancel) | `runFromDlg()` |
| 3312 | `#engSave` click | `saveEngines(false)` |
| 3313-3316 | `#dlgEng` close | if `#dlgStory` open: `updEngineUi()`, `fillModelSel(dsModel, dsEngSel.value, dsModel.value || defModel(...))`; if `#dlgRun` open: `fillEngSel(drEng, drEng.value)`, `fillModelSel(drModel, drEng.value, drModel.value || defModel(...))`, `updRunUi()` |
| 3318 | Enter (not composing) in an `input` of `#fEng` / `#fRun` / `#fStory` | `preventDefault`; run `saveEngines(false)` / `runFromDlg()` / nothing |
| 3319, 3329 | `#fEng`, `#fStory` submit (not cancel) | `preventDefault()` (only the cancel buttons close) |
| 3322-3323 | `#dsLoad` click -> `#dsFile.click()`; `#dsFile` change | `loadIntoText(files[0])`, then reset `value=''` so the same file can be chosen again |
| 3324 | `#dsText` input | `updWc` |
| 3325-3326 | `#dsText` dragover / drop | allow drop; first dropped file -> `loadIntoText` |
| 3327-3328 | `#dsSave` / `#dsGo` | `submitStory(false)` / `submitStory(true)` |
| 3330-3332 | `#fBeat` submit (not cancel), `#dbOk`, `#dbDel` | `saveBeat()`, `saveBeat()`, `deleteBeat()` |
| 3333 | `#dbPos` input | `dbPosOut = value + '%'` |
| 3334 | `#dbMatch` change | `dbRel.disabled = !value` |
| 3362, 3366 | boot: claude.ai ready / server answers | `updEngineUi()` |

Note (existing page bug, keep or fix in the page): `#fBeat` has no Enter handler, so Enter in `dbLabel` or `dbNote` does
implicit submission through the form's first submit button, the header **Close** (`value="cancel"`): the dialog closes
**without saving**. The other three forms guard against exactly this (comment at 3317).

---------------------------------------------------------------------------------------------------------------------

## 4. Page functions: exact behaviour

### 4.1 `toast(msg, err)` (2721)
`#toast.textContent = msg; className = 'toast' + (err ? ' err' : ''); hidden = false; clearTimeout(toastT);
toastT = setTimeout(hide, err ? 6500 : 2800)`. One toast at a time; a new one replaces the old and restarts the timer.

### 4.2 `tipFor(k)` (2722-2728)
`k` is a map key: `'c|<canonEventId>'` or `'f|<ficSid>|<ficEventId>'` (map.md). Returns HTML:
* Canon: `i` = index of the event in `orig().an.events`:
  `<b>${i+1}. ${esc(e.title)}</b><span class="m">${WLBL[e.weight] || e.weight} · ${esc(e.fn)} · ${Math.round(e.pos)}%</span><br>${esc(trunc(e.summary, 160))}`
* Fanfic: `f = P.stories[sid]`, `e` = its event, `bt = f.al && !f.al.stale ? f.al.beats[e.id] : null`,
  `oe` = canon event `bt.o` (if `bt && bt.o`):
  `<b>${esc(e.title)}</b><span class="m">${esc(trunc(f.title, 40))} · ${Math.round(e.pos)}%</span><br>` +
  (`oe` ? `${REL[bt.rel].verb} canon ${canonNum(oe.id)}: ${esc(oe.title)}` : `bt` ? `New in fic` : `Not compared yet`) +
  (`bt && bt.note` ? `<br><span class="m">${esc(trunc(bt.note, 140))}</span>` : '').
* Edge: an unknown event id throws (TypeError); the map only renders existing keys. A beat whose `o` names a missing canon
  event shows "New in fic".

### 4.3 `confirmBox(title, msg, yes = 'Confirm')` (2731-2733)
Sets `dcTitle`, `dcMsg` (textContent), `dcYes` text; `returnValue = ''`; `onclose` resolves `returnValue === 'yes'`
(Escape and Cancel -> false); `showModal()`. Callers: remove fanfic (3234), delete project (3062).

### 4.4 `setDsTab(which)` (2734-2739) and `loadOtherList()` (2740-2745)
* `aria-selected` on the two tabs; `dsPaste.hidden = which !== 'paste'`; `dsOther.hidden = which !== 'other'`;
  `dsSave` and `dsGo` hidden unless `paste`. `which === 'other'` -> `loadOtherList()`.
* `loadOtherList`: shows `<p class="note">Loading…</p>`, awaits `otherFics()`, then for each item
  `<label><input type="radio" name="dsOther" value="${i}"><span><b>${esc(title)}</b><br><span class="note">${esc(pname)}${author ? ' · ' + esc(author) : ''}${analysed ? '' : ' · not analysed'}</span></span><button class="btn sm pri" type="button" data-copy="${i}" style="margin-left:auto">Add</button></label>`
  or `<p class="note">No fanfics in your other projects yet.</p>`. The list is stored on the element (`box._list`); the
  "Add" button's index refers to it. The radios do nothing.
* `otherFics()` (1054-1068, storage.md): every **fanfic** (role `fanfic`, never originals) of every stored project other
  than the open one: `{pid, pname, sid, title, author, analysed: !!an}`; then, **unless the open project is the example**,
  the example's three fanfics `{pid: 'example', pname: 'Example project', sid, title, author, analysed: true}`. Order:
  stored projects in storage order, stories in `stories` key order, example last. Errors reading storage are swallowed
  (partial or empty list).
* Python port: `GET /api/projects/{pid}/other-fanfics` returns that list (same order rules); the page's "Add" should send
  `{fromPid, fromSid}` rather than an index (more robust; same effect).

### 4.5 `fillEngSel(sel, cur)` (2747-2750)
Options for every key of `ENG` in order (today `claude, api, ollama, quick`; Python: `api, ollama, quick`):
`<option value="${e}"${engUsable(e) ? '' : ' disabled'}>${esc(ENG[e].name)}${st.ok ? '' : ` (${esc(st.why || 'unavailable')})`}</option>`
with `st = engState(e)`. Then `sel.value = engUsable(cur) ? cur : 'quick'`.
Facts the port must keep (llm.md has the definitions):
* `engUsable('ollama') === SRV.on` - Ollama is selectable whenever the server answers, even when Ollama is unreachable
  or no model is chosen (label then reads e.g. "Ollama (local model) (not reachable)"); the job waits/retries, or fails
  with "Choose an Ollama model in Engine settings." (server 872-874).
* Other engines: usable iff `engState(e).ok`. `why` strings: `needs the local server`, `no API key`, `key not working`,
  `not reachable` (and drop: `checking…`, `only on claude.ai`).
* Names: `api` "Claude API", `ollama` "Ollama (local model)", `quick` "Quick offline (approximate)".

### 4.6 `fillModelSel(sel, eng, cur)` (2751-2765)
1. `same = sel.dataset.eng === eng; sel.dataset.eng = eng` (set first, so a late repaint for another engine is dropped).
2. Not a server engine (`quick`; drop `claude`): one option, value `''`, text `No model needed` (`claude`: `Chosen by
   claude.ai`), `disabled = true`; return.
3. `disabled = false`. `paint(list, keep)`: `def = srvDefModel(eng)` (server's `ANTHROPIC_MODEL` / `OLLAMA_MODEL`);
   `want = (keep && sel.value) || cur || ''`; `ids = list ids` minus any `sameModel(id, def)`; if `want` is non-empty, not
   in `ids` and not `sameModel(want, def)`, put it first; options: `<option value="">Default${def ? `: ${esc(def)}` : ''}</option>` + one per id
   (text = id); `sel.value = ids.includes(want) ? want : ''`.
4. `paint(SRV.models[eng] || [], same)` at once (cached list), then `list = await modelList(eng)` (GET
   `/api/models?provider=anthropic|ollama`, 12 s timeout) and, if `sel.dataset.eng` is still `eng`, `paint(list, true)`.
* `sameModel(a, b)`: both non-empty and equal, or equal after removing a trailing `:latest`.
* Value `''` means "the server's default model" everywhere (jobs store `model: ''`).

### 4.7 `engNoteText(eng)` (2766-2775) - texts (quote exactly)
`o = SRV.cfg.ollama || {}`; `local = /^(https?:\/\/)?(localhost|127\.|\[?::1)/i.test(o.host || 'localhost')`.
* `claude` (drop): "Claude reads for story function and motive, on your own Claude account. Long texts are read in parts."
* `api`: "The Claude API reads for story function and motive. The local server sends the text with the key from your .env
  file. Long texts are read in parts."
* `ollama`: `A model in Ollama ${local ? 'on this computer' : `at ${o.host}`} reads the text${local ? ', so it never leaves your machine' : ''}. Local models are slower and less exact than Claude; long texts are read in parts sized to the model's context (${Number(o.numCtx || 16384).toLocaleString()} tokens).${o.ready === false ? ' Ollama is not reachable right now: jobs will wait and retry.' : ''}`
* `quick`: "Quick analysis finds events and names by keywords, without a model. Treat its matches as a starting point."
* Unknown engine: `''`.

### 4.8 `updEngineUi()` (2776-2782)
Return if `#dsEngSel` has no options (dialog never opened). `was = value`; `fillEngSel(sel, sel.dataset.auto ? defEng() : was)`
(**the story dialog follows the default engine until the user picks one**: `data-auto='1'` is set on open and removed on
change, 3308). If the value changed: `fillModelSel(dsModel, value, defModel(value))`. `dsDeep.disabled = value === 'quick'`.
`dsEngNote.innerHTML = esc(engNoteText(value)) + ' <button class="linkbtn" type="button" data-act="engines">Engine settings</button>'`.
Called on open, on engine change, when the engine dialog closes, and when the server/claude.ai becomes available at boot.

### 4.9 `openStoryDlg(mode, sid)` (2783-2797)
* `ui.dlg = {mode, sid}`; `s = sid ? P.stories[sid] : null`.
* Title: `addfic` "Add a fanfic"; `newproject` "New comparison project"; `edit` `Edit “${trunc(s ? s.title : '', 40)}”`.
* `dsNameRow` only for `newproject`; title label "Original title" if `newproject` or `s.role === 'original'`, else
  "Fanfic title"; tabs only for `addfic`.
* Fields: `dsName = ''`; title/author/text = the story's (edit) or `''`.
* `dsGo`: edit "Save and re-analyse", newproject "Create and analyse", addfic "Add and analyse".
  `dsSave`: edit "Save", newproject "Create without analysing", addfic "Add without analysing".
* Engine: `fillEngSel(dsEngSel, defEng())`, `data-auto='1'`, `fillModelSel(dsModel, value, defModel(value))`,
  `dsDeep.checked = false`; `updEngineUi(); updWc(); setDsTab('paste')`; `showModal()`; focus `dsName` (newproject) or
  `dsStoryTitle`.
* Edge: `edit` with a missing story opens with empty fields and the submit later throws (5.3). Python: the page should
  fetch the story (including `text`) when opening `edit`, and a missing story -> toast "Could not load that text." (new
  wording; today there is no message) or simply not open.
* Python needs: for `edit`, the story's `title`, `author`, `text` (the full text; see 9.3 on large texts) and its `role`.

### 4.10 `updWc` (2798)
`n = wordCount(dsText.value)`; `dsWc = `${n.toLocaleString()} words${n > 25000 ? ' · long texts are read in parts' : ''}``.
Computed in the page on every keystroke (must stay client-side). `wordCount` = number of `/\S+/g` matches (core.md 2.5).

### 4.11 `openBeatDlg(sid, eid, pos)` (2848-2867)
1. `s = P.stories[sid]`; return if `!s || !s.an` (no dialog).
2. `e = eid ? s.an.events.find(id === eid) : null` (an unknown eid opens an "Add a beat" dialog).
3. `ui.edit = {sid, eid: e ? e.id : null, an: s.an, oan: orig() ? orig().an : null, pid: P.id}` - the analyses the dialog
   was built from (staleness guard, 5.5).
4. Title: `e` ? (`s.role === 'original'` ? "Edit canon beat" : "Edit or rematch beat") : "Add a beat".
5. `dbLabel = e ? e.title : ''`, `dbSum = e ? e.summary : ''`, `dbWeight = e ? e.weight : 'minor'`.
6. `dbFn` options: `[...new Set([...FNS, e ? e.fn : ''])].filter(Boolean)` (FNS order, plus the beat's own function at the
   end if it is not one of FNS, so it is preserved); the beat's `fn` is selected; **a new beat selects the first option,
   `setup`**.
7. `p0 = e ? e.pos : clamp(Number(pos) + 2, 0, 100)` (a new beat goes 2 % after the beat where "Add beat" was clicked);
   `dbPos = Math.round(p0)`, `dbPosOut = Math.round(p0) + '%'`. (If `pos` were missing, `p0` is NaN: the range shows its
   default 50 and the label "NaN%"; unreachable today.)
8. `isFic = s.role === 'fanfic' && s.al && !s.al.stale && orig() && orig().an`; `dbMatchBox` and `dbNoteRow` shown only if
   `isFic`. If `isFic`: `b = e ? s.al.beats[e.id] : null`; `dbMatch` = `<option value="">None: new in this fic</option>` +
   for each canon event (index `i`) `<option value="${esc(x.id)}"${b && b.o === x.id ? ' selected' : ''}>${i + 1}. ${esc(trunc(x.title, 50))}</option>`;
   `dbRel = b && b.o ? b.rel : 'same'`; `dbNote = b ? b.note || '' : ''`; `dbRel.disabled = !dbMatch.value`.
   **If not `isFic`, `dbMatch`/`dbRel`/`dbNote` keep whatever a previous opening left in them** (see 5.5, risk R6).
9. `dbDel.hidden = !e`; `showModal()`; focus `dbLabel`.
Python needs: the story's `an.events`, `role`, `al` (beats + stale flag), the original's `an.events`, plus the
precondition token (5.5).

### 4.12 `openRunDlg(kind, sid)` (2914-2925), `updRunUi` (2926), `runFromDlg` (2927-2933)
* `openRunDlg`: return if the story is missing. `ui.run = {kind, sid}`. Title `${kind === 'analyse' ? 'Analyse' : 'Compare'} “${trunc(s.title, 40)}”`.
  Lede:
  - analyse + original: "Maps the original's beats, characters and motives. Every analysed fanfic is then compared with it again."
  - analyse + fanfic: "Maps this fanfic's beats, characters and motives, then compares them with the original."
  - compare: "Matches this fanfic's beats and characters with the original again, keeping both analyses as they are."
  `drDeepRow.hidden = kind !== 'analyse'`. `fillEngSel(drEng, defEng())` (no `data-auto`: the run dialog does not follow
  later default changes), `fillModelSel(drModel, drEng.value, defModel(drEng.value))`, `drDeep.checked = false`,
  `drRemember.checked = true`, `updRunUi()`, `showModal()`.
* `updRunUi`: `drDeep.disabled = eng === 'quick'`; `drNote.textContent = engNoteText(eng)`; `drGo` text "Run now" for
  quick, else "Add to queue".
* `runFromDlg`: return if no `ui.run`. `eng = drEng.value`; `model = isSrvEng(eng) ? drModel.value : ''`;
  `deep = kind === 'analyse' && eng !== 'quick' && drDeep.checked`. If `drRemember.checked && eng !== 'quick'`: remember
  `cbm:engine = eng` and, for server engines, `cbm:model:<eng> = model` (may be `''` = server default). Close; then
  `enqueue(kind, sid, {eng, model, deep})` and, when it settles, `renderTab()` if the Sources tab is shown.
* Python: `POST /api/jobs {kind, pid, sid, eng, model, deep, remember}`; the enqueue checks and toasts are listed in 5.9.
  **Quick is never remembered** as the default.

### 4.13 Engine settings functions (2936-3045): see section 7.

---------------------------------------------------------------------------------------------------------------------

## 5. Edit operations (Python is the source of truth)

General rules for every op below:
* Applied by Python to the **latest stored copy** under the project's lock; `rev + 1`; `updated = now_iso()`; one undo
  step recorded (core.md 6.5) unless stated; an event is pushed to every open page (storage.md / core.md 5.2).
* **Example project**: an op addressed to pid `'example'` first materializes it (new id `'p' + rid()`, `created = now`,
  `sample` false; core.md 4.4/4.5) and the response carries the new `pid`; the page switches to it and stores it as last
  opened. Applies to `add_fanfic`, `edit_story`, `copy_fanfic`, `save_beat`, `delete_beat`, `remove_fanfic`, and
  enqueue (2358). The beat precondition token must still match after the id change (it is computed from content, 5.5).
* Errors: HTTP 4xx with `{error: {code, message}}`; the page toasts `message` as an error toast (6500 ms). Codes proposed
  below; messages are the exact strings used today where one exists.
* Ids: story `'s' + rid()`, project `'p' + rid()`, new beat `'e' + rid()[:6]` (core.md 2.2). Python should additionally
  ensure the new beat id is not already used in that analysis (today unchecked; collision is astronomically unlikely).
* Timestamps: `now_iso()` exactly as core.md 2.6 (`YYYY-MM-DDTHH:MM:SS.sssZ`); `textEdited > analyzedAt` is a **string**
  comparison (tabs.md: "The text was edited after the last analysis.").
* Numbers: `pos` from the beat dialog is an integer; store it as a JSON integer (not `37.0`), see R9.

### 5.1 `create_project` (from `submitStory` in `newproject` mode, 2822-2826)
Input: `{name, title, author, text, analyse?: {eng, model, deep, remember}}`.
Checks (in this order, same as the page):
1. `title.strip()` empty -> `title_required`, "Give it a title." (page focuses the title field).
2. If `analyse` and `text.strip()` empty -> `text_required`, "Paste or load the text to analyse." (page focuses the text).
Effect: new project
```
{ id: 'p'+rid(), name: name.strip() or f'{title}: fanfic comparison', created: now, updated: now,
  originalId: sid, ficIds: [], hidden: [],
  stories: { sid: { id: sid, role: 'original', title, author, text,
                    engine: None, analyzedAt: None, an: None, al: None } } }      # sid = 's'+rid()
```
(`title`, `author` trimmed; `text` not trimmed, only newline-normalized; no `model`/`textEdited` keys at creation.)
Not undoable (the new project starts with an empty undo stack). Page then opens it: `ui.undo=[]`, `ui.sel=null`,
`ui.fic=null`, last-opened = new id. Today `flushSave()` runs first so the previous project's pending edits are written
(Python: nothing to flush; ops are already applied). Then, if `analyse`: enqueue `analyse` on the new original (5.9).

### 5.2 `add_fanfic` (2827-2830)
Input `{pid, title, author, text, analyse?}`; same checks 1-2. Effect (undoable):
`stories[sid] = {id: sid, role: 'fanfic', title, author, text, engine: None, analyzedAt: None, an: None, al: None}`;
`ficIds.append(sid)`. Response includes `sid`; the page sets `ui.fic = sid` (highlights the new lane). Then optional
enqueue `analyse` (5.9).
The page only opens this dialog when the project has an original (3221; `#bAddFic` 3290 does not check, but every project
has one). Python should still accept it (no original check today).

### 5.3 `edit_story` (2831-2834)
Input `{pid, sid, title, author, text, analyse?}` (title/author/text as shown in the dialog). Same checks 1-2.
Effect (undoable): `changed = (stored.text != text)`; set `title`, `author`, `text`; if `changed`: `textEdited = now`.
Nothing else: `an`/`al`/`analyzedAt` are kept (the Sources tab then warns "The text was edited after the last
analysis."). Then optional enqueue `analyse` with the chosen engine.
* Missing story: today a TypeError (silent failure in the console). Python: `not_found`, suggested message "That text is
  no longer in this project." (new wording).
* Concurrency (behaviour to keep): today the page writes all three fields, and the cross-tab merge keeps another tab's value
  for a field this tab left unchanged *as of its last merge*. Python equivalent and recommended: the page sends **only the
  fields the user changed** relative to the values the dialog was opened with (`title`, `author`, `text` each optional);
  Python sets only those. `textEdited` is set only when `text` was sent and differs from the stored text.

### 5.4 `copy_fanfic` (from `copyFromOther`, 2837-2847)
Input `{pid, fromPid, fromSid}`.
1. Page closes the dialog first. Python loads the source: `fromPid == 'example'` -> the example's story
   (`makeSample().stories[fromSid]`); else the stored project's story. Missing project/story -> `not_found`,
   "Could not load that fanfic."
2. `copy = deepcopy(src)`; `copy.id = new sid`; `copy.role = 'fanfic'`; `copy.al = None`. **Everything else is kept**:
   `title`, `author`, `text`, `engine` (e.g. `'sample'`, `'quick'`, `'api'`), `model`, `analyzedAt`, `textEdited`, `an`.
   (Key order today: the source's keys, with `id`/`role`/`al` overwritten in place.)
3. Undoable: `stories[sid] = copy`; `ficIds.append(sid)`. Page: `ui.fic = sid`; toast `Added “${copy.title}”.`
4. If `copy.an` and the target project's original has `an`: enqueue `compare` for the copy with
   `eng = 'quick' if copy.engine == 'quick' else defEng()`, model = remembered default for that engine, `deep` false,
   not quiet (so the usual "queued" toast appears for non-quick engines). Note: the example's fanfics have
   `engine: 'sample'`, so they are compared with the default engine.
* The source is **not** required to be a fanfic by the op (the list only offers fanfics); Python may reject a non-fanfic
  source (deliberate tightening, harmless).

### 5.5 Beat edits: precondition token (from `beatDlgStale`, 2874-2882)
Today: before `saveBeat`/`deleteBeat`, the page checks `P && P.id === d.pid`, the story still exists, `s.an === d.an`
and `(orig() ? orig().an : null) === d.oan` - **object identity**. Identity changes whenever the analysis object is
replaced: a re-analysis landing (in this tab, from the queue, or merged from another tab), another tab's beat edit on the
same story or on the original (the merge replaces the whole `an` field), an undo. This tab's own beat edits mutate in place
(but the dialog is closed by then). Comparison results (`al`) are **not** part of the check. On failure: close the dialog,
`render()`, error toast "That text was analysed again or removed while the dialog was open, so the beat was not changed.
Open it again." and change nothing.
Why: beat ids are positions in an analysis (`e1..eN` after each analysis), so after a re-analysis the same id can name a
different beat.

Python equivalent:
* When the page opens the beat dialog it records `base = {sid, anFp: fp(story.an), origAnFp: fp(original.an or None),
  alUsable: <isFic as computed in 4.11 step 8>}` where `fp` is a server-computed fingerprint (Python sends it with the
  project, e.g. `story.anFp`; or the page sends the story's `rev`-independent fingerprint it was given). Never compute
  fingerprints in JS and compare with Python's (JSON number formatting differs; storage.md 4.6).
* `save_beat` / `delete_beat` carry `base`. Python, under the lock, after materialization: the story must exist, `fp(an)`
  and `fp(original.an)` must equal the base values; otherwise error `stale` (HTTP 409) with the message above. The page
  closes the dialog, re-renders, toasts.
* Recommended addition (fixes R6): also reject with `stale` when `alUsable` differs from the current
  `role == 'fanfic' and al and not al.stale and original.an` (the dialog showed no match controls but a comparison landed
  meanwhile, or the reverse). Today this case silently writes stale form values (R6).
* A pure content fingerprint is slightly more lenient than identity (a re-analysis that produced byte-identical output
  passes); that is safe because ids are then identical too.

### 5.6 `save_beat` (from `saveBeat`, 2883-2901)
Input `{pid, sid, eid | null, base, title, summary, weight, fn, pos, match?}` where `match = {o: canonId | null, rel, note}`
is sent only when the dialog showed the match box (`alUsable`).
Page checks before sending: `beatDlgStale()` (now: the server's `stale`), then `title = dbLabel.value.trim()`; empty ->
focus `dbLabel` and **return silently** (no toast; dialog stays open). Python repeats: empty title -> `title_required`
(page shows nothing new; it already blocked it).
Effect (undoable), in this order:
```python
s = p['stories'][sid]
e = next((x for x in s['an']['events'] if x['id'] == eid), None) if eid else None
new_id = eid
if e is None:                                   # new beat, or (unreachable after the stale check) eid vanished
    new_id = 'e' + rid()[:6]
    e = {'id': new_id, 'chars': [], 'drivers': [], 'outcome': ''}
    s['an']['events'].append(e)
e['title'] = title                              # trimmed, newlines removed
e['summary'] = summary.strip()                  # newline-normalized
e['weight'] = weight                            # 'major' | 'minor' | 'detail'
e['fn'] = fn                                    # any string offered by the dialog (FNS or the beat's previous fn)
e['pos'] = pos                                  # int 0..100 (range input); NOTE: an existing 37.4 becomes 37 even if untouched
s['an']['events'].sort(key=lambda x: x['pos'])  # stable; ids are NOT renumbered
if s['role'] == 'fanfic' and s.get('al') and not s['al'].get('stale'):
    o = match['o'] or None                      # '' -> None
    prev = s['al']['beats'].get(e['id'], {})
    if o:
        s['al']['beats'][e['id']] = {'o': o, 'rel': match['rel'],
                                     'sim': prev.get('sim') if prev.get('o') == o else 0.6,
                                     'note': match['note'].strip()}
    else:
        s['al']['beats'][e['id']] = {'o': None, 'rel': 'new', 'sim': 0, 'note': match['note'].strip()}
    fix_omitted(p, s)
if s['role'] == 'original':
    for fid in p['ficIds']:
        f = p['stories'].get(fid)
        if f and f.get('al') and not f['al'].get('stale'): fix_omitted(p, f)
return new_id
```
Details to keep:
* `sim`: kept from the previous entry only if the canon match is unchanged (`prev.o === o`); otherwise `0.6`. A new-in-fic
  entry gets `sim: 0`. If the previous entry had no `sim` and the same `o`, JS writes `sim: undefined` (key dropped in JSON):
  Python should omit the key in that case, or write the previous value (absent) - do not invent 0.
* `note` always replaces the previous note (an empty field clears the model's note).
* `rel` is `same` | `altered` | `inverted` (the select); `o === null` iff `rel === 'new'` (core.md 3.7 inv. 5).
* `match` absent (dialog had no match box) and al usable: with the recommended `stale` check this cannot happen; if the
  check is not adopted, Python must not write from absent fields: leave an existing entry unchanged and give a new beat
  `{o: None, rel: 'new', sim: 0, note: ''}` (deliberate fix of R6), then `fix_omitted`.
* Editing a canon beat runs `fix_omitted` for every non-stale fic so a **new canon beat appears in every fic's `omitted`**
  (with note `''`).
* New event key order: `id, chars, drivers, outcome, title, summary, weight, fn, pos` (matters only for byte-identical
  JSON exports; existing events keep their key order).
Page after success: `ui.sel = {t: role === 'original' ? 'c' : 'f', fid: sid, id: new_id}`, `render()`, `revealSel()`
(zooms in if the beat's tier is hidden at the current zoom). The response must return `new_id` (and the new `pid` if the
example was materialized). No toast.

### 5.7 `delete_beat` (from `deleteBeat`, 2902-2911)
Input `{pid, sid, eid, base}`. No confirmation dialog. Precondition as 5.5. Effect (undoable):
```python
s = p['stories'][sid]
s['an']['events'] = [e for e in s['an']['events'] if e['id'] != eid]
if s['role'] == 'original':
    for fid in p['ficIds']:
        f = p['stories'].get(fid)
        if not f or not f.get('al') or f['al'].get('stale'): continue
        for b in f['al']['beats'].values():
            if b.get('o') == eid:
                b['o'] = None; b['rel'] = 'new'; b['note'] = 'Its canon beat was deleted.'   # sim is KEPT as it was
        fix_omitted(p, f)
elif s.get('al'):                         # fanfic: note - no stale check here (runs on a stale al too)
    s['al']['beats'].pop(eid, None)
    fix_omitted(p, s)
```
* Stale fic alignments keep beats pointing at the deleted canon id (they are hidden until compared again).
* Deleting from a fanfic with `al` null only removes the event. No re-sort, no renumbering.
* Page after success: close dialog, `ui.sel = null`, `render()`, toast "Beat deleted. Undo is above the map."

### 5.8 `fix_omitted(p, f)` (2868-2873) - python
```python
def fix_omitted(p, f):
    o = p['stories'].get(p['originalId'])
    if not o or not o.get('an') or not f.get('al'): return
    used = {b.get('o') for b in f['al']['beats'].values() if b.get('o')}      # truthy o only
    om = f['al']['omitted']
    ids = {e['id'] for e in o['an']['events']}
    for k in list(om.keys()):
        if k in used or k not in ids: del om[k]
    for e in o['an']['events']:
        if e['id'] not in used and e['id'] not in om: om[e['id']] = ''
```
Invariant afterwards: `keys(omitted)` == canon event ids not referenced by any beat; notes of beats that stay omitted are
kept; newly omitted beats get `''`; key order = surviving keys in their old order, then new ones in canon order (JS object
key order for non-numeric keys equals insertion order, as in Python dicts). JS would throw if `al.omitted` were missing;
Python may `setdefault('omitted', {})` defensively.

### 5.9 Enqueue from these dialogs (calls `enqueue`, 2355-2381; queue area owns it)
Callers here: `submitStory` (`analyse` with dialog engine/model/deep), `runFromDlg` (kind from dialog), `copyFromOther`
(`compare`). Arguments: `eng`; `model` only for server engines (`''` = server default; for `copyFromOther` omitted ->
remembered default `defModel(eng)`); `deep = !!deep && eng !== 'quick'`.
Checks and messages the dialogs rely on (Python must return these codes/messages; queue spec has the full detail):
* engine `claude` not ready: "Claude is not available here. Choose another engine." (drop)
* server engine and server not answering: "Start the local server to use ${ENG[eng].short}: run npm start, then open
  http://localhost:8787." (page-side only; reword for Python, the page cannot reach Python at all in that case)
* `analyse` with empty text: `Add the text of “${trunc(title, 30)}” first.`
* `compare` with no analysed original: "Analyse the original first."; with an unanalysed fanfic: "Analyse this fanfic first."
* duplicate of a queued job (same kind, pid, sid, eng, model, deep): "That is already in the queue." (normal toast)
* success, non-quick, not quiet: `${kind === 'analyse' ? 'Analysis' : 'Comparison'} of “${trunc(title, 32)}” queued with ${engDesc(eng, model)}${ahead ? `, after ${ahead} other job${ahead === 1 ? '' : 's'}` : ''}.`
  (`engDesc` = `ENG[e].short` + for server engines ` · ${model || srvDefModel(e) || 'default model'}`).
* Remembering the engine: `submitStory` remembers when `analyseNow && eng !== 'quick'` (no checkbox); `runFromDlg` when
  `drRemember` is checked and `eng !== 'quick'`. Model remembered only for `api`/`ollama`. Python: `remember: true` on the
  enqueue request (or a separate `POST /api/prefs`), see 12.1.
* The remember write happens **before** enqueue checks, so a rejected enqueue still changes the default (keep or fix;
  harmless).

### 5.10 `remove_fanfic` (event handler 3234; listed in tabs.md/core.md) - for completeness
After `confirmBox` true: (not example) cancel the story's live jobs, remove `sid` from `ficIds`, delete the story;
undoable; toast "Removed. Undo is above the map." Undo restores the story but not the cancelled jobs.

---------------------------------------------------------------------------------------------------------------------

## 6. Story dialog submit (`submitStory`, 2814-2836) - page part

1. `d = ui.dlg`; `title = dsStoryTitle.value.trim()`; `text = dsText.value` (not trimmed); `author = dsAuthor.value.trim()`.
2. `!title` -> focus title, error toast "Give it a title.", return (dialog stays open).
3. `analyseNow && !text.trim()` -> focus text, error toast "Paste or load the text to analyse.", return.
4. `eng = dsEngSel.value || 'quick'`; `model = isSrvEng(eng) ? dsModel.value : ''`; `deep = eng !== 'quick' && dsDeep.checked`.
5. If `analyseNow && eng !== 'quick'`: remember engine (and model for server engines).
6. Close the dialog (before any await).
7. By mode: `newproject` -> 5.1 (name from `dsName.value.trim()`), `addfic` -> 5.2, else `edit` -> 5.3 with `d.sid`.
8. If `analyseNow`: enqueue `analyse` on the resulting `sid` with `{eng, model, deep}`.
Python: one request per submit is preferable (`{op, fields, analyse: {...}|null}`) so create/add + enqueue are atomic from
the page's view and the example materialization id is shared.

---------------------------------------------------------------------------------------------------------------------

## 7. Engine settings dialog (2935-3045) - page; contract with Python

### 7.1 `openEngDlg()` (2938-2950)
1. `engMsg = ''`; close every open `<dialog>` except `dlgEng`, `dlgStory`, `dlgRun` (those stay open underneath and are
   refreshed when this one closes, 3313-3316).
2. `renderEngBody()`; `showModal()`.
3. If not on claude.ai and the page is served over http(s) (Python: always): `was = SRV.on`; `engMsg = 'Checking engines…'`;
   `await probeServer(true)` (GET `/api/config?probe=1`: the server waits for fresh probes of both providers; page timeout
   25 s); if the dialog was closed meanwhile, stop; if `was !== SRV.on || !engChanges()` -> `renderEngBody()` (refill
   untouched fields with what `.env` holds now) else `updEngStatus()` (keep the user's typing); `engMsg = ''`; `render()`;
   if `SRV.on`: `modelList('api').then(updEngLists)`.

### 7.2 `renderEngBody()` (2952-2987)
`engShown = SRV.cfg` (diff base). `c = SRV.cfg || {}`, `a = c.anthropic || {}`, `o = c.ollama || {}`.
* "Claude on claude.ai" fieldset (2955): **drop**.
* Server not answering (`!SRV.on`): hide `engSave`; body = help fieldset "Claude API and Ollama" (2958-2962):
  "These run through a small local server that keeps your API key in a `.env` file, out of the browser." + steps
  "In the project folder run `npm install`, then `npm start`." / "Open `http://localhost:8787`." / "Set your Claude API key
  or Ollama model here, or in `.env` (start from `.env.example`)." + note "For the Claude API you can skip the key: run
  `ant auth login` once, then start the server. For Ollama, install it from ollama.com and pull a model first, for example
  `ollama pull llama3.1`." + (not claude.ai) a "Check again" button `#engRetry`. **Python: rewrite the steps for the Python
  launcher** (e.g. "run `python -m canon_beat_mapper`"; the page is served by Python, so this state now means "the
  program stopped or the page lost its connection"). Whether `ant auth login` credentials are honoured depends on the Python
  SDK (llm.md); drop that sentence if not.
* Server answering: show `engSave`; fieldsets:
  - **Claude API**: status `#esApi`; "API key" password `#eaKey` (`autocomplete=new-password`, `spellcheck=false`), hint
    `a key ending ${keyHint} is saved; leave blank to keep it` if `keySet` else `from console.anthropic.com; or leave blank
    and sign in with ant auth login`; placeholder `Keep the saved key` / `sk-ant-…`; if `keySet`: checkbox `#eaClear`
    "Remove the saved key"; "Model" text `#eaModel` (value `a.model`, `list="eaModels"`); "Effort" select `#eaEffort`
    (EFFORTS; selected `a.effort || 'high'`; hint "deep reads go one step higher"); Test button `data-etest="anthropic"` +
    status span `#etAnthropic` (`role=status`).
  - **Ollama**: status `#esOll`; "Host" `type=url` `#eoHost` (value `o.host`); "Model" `#eoModel` (value `o.model`,
    `list="eoModels"`, placeholder `e.g. llama3.1`); "Context size" number `#eoCtx` (`min=2048 max=1048576 step=1024`,
    value `o.numCtx || 16384`, hint "num_ctx, in tokens; 16384 or more suits long stories"); "Requests at once" number
    `#eoConc` (`min=1 max=8`, value `o.concurrency || 1`, hint "1 unless Ollama runs several in parallel"); "API key"
    password `#eoKey` (hint "optional: only for a remote Ollama behind a proxy that asks for one"; placeholder
    `Keep the saved key` / `Not needed for a local Ollama`); if `keySet`: `#eoClear` "Remove the saved key"; Test button
    `data-etest="ollama"` + `#etOllama`.
  - `<p class="note" id="engFile">`.
  Then `updEngStatus(); updEngLists()`.
* Note: `keyHint` from the server already starts with `…` (server 840: `'…' + last 4`), so the text reads "a key ending
  …abcd". Python must send the same `keyHint` format and **never the key**.

### 7.3 `updEngLists()` (2988-2991)
`<datalist id="eaModels">` from `SRV.models.api`, `eoModels` from `SRV.models.ollama`: `<option value="${esc(id)}">${esc(name !== id ? name : '')}</option>`.

### 7.4 `updEngStatus()` (2992-3003) - status texts (quote exactly)
`stLine(ok, txt)` = `<span class="dot ${ok === true ? 'ok' : ok === false ? 'bad' : ''}"></span><span>${txt}</span>` (txt is HTML).
* `#esApi`: `stLine(a.ready, …)` with: `ready === true` -> `Ready${a.keySet ? '' : ', signed in without a key'}.`;
  `ready === false` -> `Not working: ${esc(a.error || 'unknown error')}`; else `keySet` -> `A key ending ${esc(keyHint)} is
  saved; not tested yet.`; else `No key saved.`
* `#esOll`: `names = SRV.models.ollama ids`; `missing = o.ready === true && o.model && !names.some(n => sameModel(n, o.model))`;
  dot: ok if `ready === true && !missing`, bad if `ready === false || missing`, else neutral. Text: `ready === true` ->
  `Running${o.version ? ` (version ${esc(o.version)})` : ''} with ${names.length} model${names.length === 1 ? '' : 's'} installed.`
  + (`missing` ? ` “${esc(o.model)}” is not one of them: run <code>ollama pull ${esc(o.model)}</code>.` : '')
  + (`!o.model` ? ' Choose a model.' : ''); `ready === false` -> `Not reachable at ${esc(o.host || '')}: ${esc(o.error || 'no answer')}`;
  else `Not checked yet.`
* `#engFile`: `Settings are saved to <code>${esc(envFile.path || '.env')}</code>${envFile.exists ? '' : ' (created on first save)'}.`
  + (`envFile.writable === false` ? ` <span class="warn">The server cannot write that file; edit it by hand.</span>` : '')
  + (`overridden.length` ? ` <span class="warn">Set in the server's shell, which wins over .env until the server restarts without it: ${names joined ', '}.</span>` : '').

### 7.5 `engChanges()` (3004-3017) - the diff rules (page)
Base `c = engShown || SRV.cfg || {}` (**the config the form was filled from**, not the latest: a form opened before another
tab saved does not overwrite that tab's changes to fields this user did not touch). `v(id)` = trimmed input value or `''`.
* Anthropic: `eaKey` non-empty -> `apiKey`; else `eaClear` checked -> `clearKey: true`. `eaModel` non-empty and `!== (a.model || '')`
  -> `model` (**an empty model field is ignored**: the Anthropic model cannot be cleared from the UI). `eaEffort !== (a.effort || 'high')`
  -> `effort` (if `.env` holds an empty effort, the form shows `high` and sends nothing unless changed).
* Ollama: `eoHost` non-empty and `!== (o.host || '')` -> `host` (cannot be cleared). `eoModel !== (o.model || '')` -> `model`
  (**can** be cleared to `''`). `ctx = Number(eoCtx)`: truthy and `!== Number(o.numCtx)` -> `numCtx` (number, may be
  fractional or out of range: the server rejects). `cc = Number(eoConc)` likewise -> `concurrency`. `eoKey`/`eoClear` as
  for Anthropic.
* Body: `{anthropic?: {...}, ollama?: {...}}` with only non-empty sections; `null` if nothing changed.
* The `min/max` attributes are not enforced (no form validation runs); the server is the only validator.

### 7.6 `saveEngines(quiet)` (3018-3033) and `testEngine(provider)` (3034-3045)
* `saveEngines`: `body = engChanges()`; none -> unless `quiet`, `engMsg = 'Nothing has changed.'`; return true.
  `engMsg = 'Saving…'`, disable `engSave`. `POST /api/settings` (JSON, header `x-cbm: 1`). If `!r.ok || !j || j.app !== 'canon-beat-mapper'`:
  `engMsg = 'Not saved: ' + (j.error.message || `the server answered ${status}`)`; return false. Else `SRV.cfg = j`;
  `renderEngBody()` (fields show what the server holds; key inputs empty); `engMsg = 'Saved to .env. Checking…'`;
  `await probeServer(true)`; `updEngStatus()`; `modelList('api').then(updEngLists)`; `engMsg = 'Saved to .env.'`; `render()`;
  return true. Network failure: `engMsg = 'Not saved: the local server did not answer.'`; return false. Always re-enable.
* `testEngine`: `say(t)` writes to `#etAnthropic`/`#etOllama`, looked up each time (saving redraws the form). If
  `engChanges()` and `!(await saveEngines(true))` -> return (unsaved edits are saved first; a failed save aborts the test).
  `say('Testing…')`. `POST /api/test {provider}`; `j` -> `say((j.ok ? '✓ ' : '✗ ') + (j.message || j.error?.message || ''))`,
  no JSON -> `say(`The server answered ${status}.`)`. If `j.models` is a non-empty array: replace
  `SRV.models[provider === 'anthropic' ? 'api' : 'ollama']` with `{id, name}` objects (strings -> `{id: m, name: m}`).
  Then `await probeServer(false)`, `updEngStatus()`, `updEngLists()`, `render()`. Network failure:
  `say('✗ The local server did not answer.')`.

### 7.7 Server contract the Python server must keep (port of server.mjs; owned by the server/llm spec, listed here because the dialog depends on every detail)
All `/api/*` requests carry header `x-cbm: 1` (CSRF guard, server 1058) and JSON bodies.
* `GET /api/config[?probe=1]` -> `configPayload()` (server 831-852):
  `{app: 'canon-beat-mapper', version: 1, envFile: {path, exists, writable}, anthropic: {keySet, keyHint, model, effort,
  baseUrlCustom, ready, error, checkedAt}, ollama: {host, model, numCtx, keySet, concurrency, ready, error, models: [names],
  version, checkedAt}, overridden: [ENV keys set in the shell]}`. `ready` is `true | false | null` (null = not probed yet).
  `probe=1` waits for fresh probes; otherwise stale probes (older than 60 s) refresh in the background.
* `GET /api/models?provider=anthropic|ollama` -> `{models: [{id, name, ...}]}` (Ollama items also `size, family, params`);
  on provider failure `{models: [], error: message}` with HTTP 200; bad provider -> 400.
* `POST /api/test {provider}` -> `{ok, message, models}`; `models` = Ollama model names (strings), always `[]` for anthropic
  (its probe lists one model only). Messages (server 973-977):
  `Connected to Ollama${version ? ' ' + version : ''} at ${host}, with ${n} model${n === 1 ? '' : 's'} installed.` +
  (no model: ` Choose a model in Engine settings.` | installed: ` "${model}" is ready.` | else ` "${model}" is not installed. Pull it with: ollama pull ${model}`);
  `Connected to the Claude API${baseUrl ? ` at ${baseUrl}` : ''}, using ${apiKey ? `the API key ending ${last4}` : 'credentials from your environment or `ant auth login`'}.`;
  failure: the probe's error text.
* `POST /api/settings {anthropic?: {apiKey?, clearKey?, model?, effort?, baseUrl?}, ollama?: {host?, model?, apiKey?, clearKey?, numCtx?, concurrency?}}`
  -> 200 with the config payload (after re-probing changed providers), 400 `{error: {code: 'bad_request', message}}`,
  500 `{error: {code: 'write_failed', message: 'Could not write <path>: <msg>'}}`. Validation (server 892-950):
  no `\r \n \0` in any string ("Values may not contain line breaks or NUL characters."); `apiKey` must match
  `^[\x21-\x7e]{8,400}$` ("…must be 8 to 400 printable characters with no spaces."); `clearKey` boolean, not together with
  a non-empty `apiKey`; `model` matches `^[\w.:\/@+-]{0,120}$`; `effort` in `['', ...EFFORTS]`; `host`/`baseUrl` http(s)
  URL without user/password, trailing slashes removed (baseUrl may be empty); `numCtx` integer 1024..1048576;
  `concurrency` integer 1..8. A rejected request must not touch the `.env` file. Writes keep comments/unknown keys, are
  atomic, mode 0600. Error responses must never echo a key (`redact`).
  Note the page's `eoCtx` `min=2048` is looser-than-server only in the UI; a typed 1500 is accepted by the server.

---------------------------------------------------------------------------------------------------------------------

## 8. File loading (`readFile` 2799-2808, `loadIntoText` 2809-2813)

### 8.1 Today
* Picker `accept` list: `.txt, .md, .markdown, .html, .htm, text/plain, text/html, text/markdown`. Drag-and-drop onto the
  textarea accepts **any** file (first file only).
* `loadIntoText(file)`: no file -> return. Name matches `/\.(docx?|pdf|epub)$/i` -> error toast "Save that file as plain
  text or HTML first, then load it." and return. Else `dsText.value = await readFile(file)`; if the title field is empty:
  `title = name.replace(/\.[^.]+$/, '').replace(/[_-]+/g, ' ')` (last extension removed, runs of `_`/`-` become one space,
  not trimmed; `.bashrc` -> `''`); `updWc()`. Any read error -> error toast "Could not read that file."
* `readFile(file)`: `t = await file.text()` (UTF-8 decode: invalid bytes -> U+FFFD, a leading BOM removed).
  HTML iff name matches `/\.html?$/i` **or** content matches `/^\s*<(!doctype|html)/i` (so a `.txt` holding HTML is
  converted too). HTML: `DOMParser(text/html)`; remove all `script, style, noscript`; append a `'\n'` text node as the last
  child of every `p, div, br, h1, h2, h3, h4, li, blockquote`; take `document.body.textContent` (`''` if no body);
  `replace(/\n{3,}/g, '\n\n')`; `trim()`. Non-HTML: returned unchanged (CRLF kept here, but the textarea normalizes it to
  LF when read back, 2.6).
* Supported formats therefore: plain text (any extension except doc/docx/pdf/epub), Markdown (as plain text, markup
  kept), HTML/XHTML-ish files. **Not** supported: .doc, .docx, .pdf, .epub (rejected by name), RTF/ODT (read as raw bytes ->
  garbage text, not rejected).

### 8.2 Python port (recommended)
`POST /api/text-from-file` (raw body or multipart, with the file name) -> `{text, title}` or `{error: {code, message}}`:
```python
REJECT = re.compile(r'\.(docx?|pdf|epub)$', re.I)       # -> 'unsupported_format', "Save that file as plain text or HTML first, then load it."
def text_from_file(name: str, data: bytes) -> str:
    t = data.decode('utf-8', errors='replace')
    if t.startswith('﻿'): t = t[1:]
    if re.search(r'\.html?$', name, re.I) or re.match(r'\s*<(!doctype|html)', t, re.I):
        return html_to_text(t)
    return t                                            # newline normalization happens in add/edit ops (2.6)
def title_from_name(name): return re.sub(r'[_-]+', ' ', re.sub(r'\.[^.]+$', '', name))
```
`html_to_text` with `html.parser.HTMLParser(convert_charrefs=True)`: normalize `\r\n`/`\r` to `\n` first (the HTML parser
does); skip text inside `script`, `style`, `noscript`, `template`, and inside `head` (title, etc.; `textContent` of body
excludes them); emit all other text exactly (whitespace between tags included); on the **end** of `p, div, h1-h4, li,
blockquote` (also when implicitly closed) and on every `br` emit `'\n'`; comments and doctype emit nothing; then
`re.sub(r'\n{3,}', '\n\n', s).strip()`. Any decode/parse exception -> `unreadable`, "Could not read that file."
The page keeps: file picker, drop target, "only fill the title when it is empty", `updWc()`, the toasts. Body size: the
Node server limits request bodies to 8 MB (`BODY_LIMIT`); keep a similar limit and return a clear error.
Exact parity with a browser DOM is not achievable with `html.parser` (implicit tag closing, misnested markup, whitespace
placement outside `<body>`); see R3.

---------------------------------------------------------------------------------------------------------------------

## 9. Page needs (data and API calls the display code in this area needs from Python)

1. **Engine availability and defaults** (`fillEngSel`, `fillModelSel`, `engNoteText`, `updEngineUi`, run dialog):
   `/api/config` payload (7.7) plus, ideally computed by Python with the `engState`/`engUsable`/`defEng` rules (llm.md):
   `engines: {api: {ok, why, usable}, ollama: {...}, quick: {ok: true, usable: true}}` and
   `defaults: {engine, model: {api, ollama}}` (the remembered choices, `''` = server default). Polled every 60 s today
   (3366) and re-probed with `?probe=1` when the engine dialog opens or after saving.
2. **Model lists**: `GET /api/models?provider=anthropic|ollama` (`{models: [{id, name, params?, size?, family?}]}`).
3. **Engine settings**: `POST /api/settings` (diff body, 7.5) -> config payload; `POST /api/test {provider}` ->
   `{ok, message, models}`.
4. **Project data for dialogs and tooltip**: the open project's stories with `id, role, title, author, an.events[]
   (id, title, summary, weight, fn, pos), al (beats {o, rel, sim, note}, omitted, stale)`; `originalId`, `ficIds`. Plus a
   per-story fingerprint of `an` (`anFp`) for the beat-dialog precondition (5.5).
5. **Story text for the edit dialog**: the full `text` of one story (`GET /api/projects/{pid}/stories/{sid}` or included in
   the project payload). Texts can be large (novels); a per-story fetch avoids sending every text on every project update.
6. **Other projects' fanfics**: `GET /api/projects/{pid}/other-fanfics` -> `[{pid, pname, sid, title, author, analysed}]`
   (example's fanfics appended unless `pid == 'example'`).
7. **Ops** (all return `{pid (new if materialized), rev, ...}` and push a project event):
   `create_project` -> `{pid, sid, job?}`; `add_fanfic` -> `{sid, job?}`; `edit_story` -> `{job?}`;
   `copy_fanfic` -> `{sid, title, job?}`; `save_beat` -> `{eid}`; `delete_beat`; `remove_fanfic`.
   Errors: `title_required`, `text_required`, `not_found`, `stale` (409), `gone` (410, project deleted elsewhere), plus the
   enqueue errors of 5.9.
8. **Enqueue**: `POST /api/jobs {kind, pid, sid, eng, model, deep, remember, quiet}` -> `{job, dup, ahead}` so the page can
   build the "queued … after N other jobs" toast (or Python returns the message text).
9. **File to text**: `POST /api/text-from-file` -> `{text, title}` (8.2).
10. **Undo availability** after beat/story ops (the toasts say "Undo is above the map."): can-undo flag in the project
    payload (core.md 6).
11. **Push events** so that an open beat dialog can be refused early (optional) and other pages re-render after these ops.

---------------------------------------------------------------------------------------------------------------------

## 10. Cross-tab and browser-only behaviour in this area, and the Python equivalent

| Today | Behaviour it provides | Python equivalent |
|---|---|---|
| Beat dialog identity check (`beatDlgStale`) | No beat edit lands on the wrong beat after a re-analysis, a removal, or another tab's edit of the same analysis or of the original's analysis | Precondition token `base` checked under the project lock; `stale` 409 (5.5) |
| Field-level merge of `edit_story` with other tabs' saves | A title change in tab A and a text change in tab B both survive | Send only changed fields; Python sets only those (5.3) |
| `mutate` + per-tab undo stack (20) | "Undo is above the map" after add/edit/copy/beat save/beat delete/remove | Python field-level undo steps per client and project (core.md 6.5) |
| `materialize()` inside `mutate`/`enqueue` | Editing or analysing the example creates a new project | Python materializes on the first op/enqueue for `'example'` and returns the new pid (core.md 4.5) |
| `flushSave()` before `newproject` | Previous project's edits are written before switching | Not needed (ops are applied immediately) |
| `engShown` diff base in the engine form | A stale form in one tab does not overwrite another tab's settings for untouched fields | Keep in the page; the server serializes `.env` writes |
| localStorage `cbm:engine`, `cbm:model:<eng>` | Remembered default engine/model, shared by all tabs of the browser | Python prefs (recommended) exposed in `/api/config`; written via `remember` |
| `ui.dlg`, `ui.edit`, `ui.run`, `box._list` | Dialog state per tab | page |

---------------------------------------------------------------------------------------------------------------------

## 11. Port risks (behaviours easy to lose or get wrong)

* R1. **Staleness guard**: porting `saveBeat`/`deleteBeat` as plain "apply to latest" ops silently edits the wrong beat after
  a re-analysis (ids `e1..eN` are reused). The `base` token is mandatory (5.5).
* R2. **Newline rules**: input fields strip CR/LF; textareas return LF only (2.6). A Python op fed by a CLI, a test, or
  `/api/text-from-file` must apply the same normalization or texts/titles will differ from browser-made ones.
* R3. **HTML to text**: `DOMParser`+`textContent` vs `html.parser` differ on head content, implicit closes and stray
  whitespace; build fixtures (AO3-style download, simple `<p>` file, `.txt` starting with `<!DOCTYPE`, file with
  `<script>`/`<style>`, nested divs) and compare with the browser output captured once.
* R4. **`sim` rules** in `save_beat` (keep previous only when `o` unchanged, else 0.6; new-in-fic 0) and in `delete_beat`
  of a canon beat (**sim kept**, note "Its canon beat was deleted.").
* R5. **`fix_omitted` scope**: canon edits run it for every non-stale fic; fic beat delete runs it even on a stale `al`;
  fic beat save only on a non-stale `al`.
* R6. **Hidden match box writes stale form values** (existing bug): if the beat dialog opened while the fic had no usable
  comparison and one landed before Save, JS writes the previous dialog's `dbMatch`/`dbRel`/`dbNote` values into the new
  alignment. Port: send `match` only when shown and add `alUsable` to the precondition (5.5).
* R7. **Position rounding**: saving an existing beat stores the slider's integer even if untouched (37.4 -> 37). Keep (or
  decide to send the original value when the slider was not moved: open question 12.5).
* R8. **New beat defaults**: weight `minor`, function `setup` (first option), position selected beat + 2 (clamped 0..100),
  `chars: [], drivers: [], outcome: ''`; events re-sorted by `pos` (stable), ids not renumbered.
* R9. **JSON numbers**: Python must write integral values as ints (`pos: 37`, `sim: 0`), not `37.0`/`0.0`; `0.6` stays.
* R10. **Copy keeps analysis metadata** (`engine`, `model`, `analyzedAt`, `textEdited`, `an`) and resets only `id`, `role`,
  `al`; compare engine is `quick` only when the source engine was `quick`, else the default engine (example fics:
  engine `sample` -> default).
* R11. **Ollama selectable when unreachable / without a model** (`engUsable('ollama') = server up`); the dialog must not
  block it; the job reports the problem.
* R12. **Remembering**: quick is never remembered; the story dialog remembers only when analysing; the run dialog only when
  the checkbox is ticked; model remembered (possibly `''`) for server engines only.
* R13. **Story dialog follows the default engine** until the user changes the engine (`data-auto`); the run dialog does not.
* R14. **Engine form diff semantics** (7.5): empty Anthropic model and empty Ollama host are ignored, empty Ollama model
  clears it; numbers sent as numbers; diff against `engShown`, not the latest config.
* R15. **`keyHint` and redaction**: the page prints `keyHint` verbatim after "a key ending"; Python must send `'…' + last4`
  and never the key, also in error messages.
* R16. **Timestamps** for `textEdited` must be JS `toISOString()` format (string comparison with `analyzedAt`).
* R17. **Messages**: every toast string in sections 5-8 is user-facing; Python errors must carry them verbatim (curly quotes
  `“ ”` and `…` included).
* R18. **Example materialization** changes the pid mid-op; the page must switch to the returned pid and the beat
  precondition must not compare pids (it compares content fingerprints).
* R19. **Enter in the beat dialog cancels** (existing page bug, section 3 note) - fix deliberately in the page if desired.
* R20. `trunc` lengths (`40`, `50`, `30`, `32`, `160`, `140`) are UTF-16 units in JS; Python-built messages use code points
  (core.md 2.8).

---------------------------------------------------------------------------------------------------------------------

## 12. Open questions

1. Where do the remembered default engine/model live: Python prefs file (shared by all browsers and a CLI) or the page's
   localStorage (per browser, as today)? Recommendation: Python, returned by `/api/config` and written by `remember`.
2. Transport for these edits: discrete op endpoints (this spec, matches core.md 6.5 / tabs.md) versus storage.md's Option A
   (page mutates and sends the whole project with `ifRev`). With Option A the JS copies of `saveBeat`/`deleteBeat`/
   `fixOmitted` stay in the page and Python needs no ops, but then Python is not the source of truth for these rules and
   a CLI cannot reuse them. The architect must pick one; the data rules above hold either way.
3. Adopt the `alUsable` precondition (fixes R6) - a deliberate behaviour change.
4. Enforce the HTML `maxlength` limits server-side (name 90, title 120, author 80, label 70, summary 400, note 160)?
   Today a file-derived title can exceed 120.
5. Keep the slider rounding of untouched beat positions (R7), or send the original `pos` when the slider was not moved?
6. Should Python add .docx/.epub/.pdf import (the page today tells the user to convert first)? Not required for parity.
7. The run dialog's `compare` mode is unreachable (no `data-kind="compare"` button exists). Keep it for completeness or drop?
8. Fix the Enter-cancels-beat-dialog page bug (R19)?
