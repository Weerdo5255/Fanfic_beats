# Missing names and cross-spec gaps

Source: `/home/user/fanfic_fix2/index.html` (read-only). Line numbers are index.html lines. Spec files referred to are the
ten in this folder (core, storage, llm, quickscore, map, tabs, queue, dialogs, exports, server).

Note on the "unclassified" list: all nine names do appear in combined table rows elsewhere (queue.md §1 rows
`jobsBcT, jobsBcBig`, `pLocks, lockProject(pid,fn)`, `jobsUiQ, jobsUiBig, jobsSig`; exports.md §1.2 rows `zAcc, zAx,
zRaf, zoomBy`, `touchPts, pinch, drag, justDragged`, `lastW, ro`, `nameW`). The
classifications below agree with those rows and add the details a porter needs. Where they refine a row, it says so.

---------------------------------------------------------------------------------------------------------------------

## 1. The nine names

| Name | Lines | Class | Summary |
|---|---|---|---|
| `jobsBcT` | 2328 (used 2329) | drop | Debounce timer of `jobsChanged` (the cross-tab "jobs changed" broadcast). |
| `pLocks` | 2445 (used 2440, 2447-2449) | both | Map `pid -> tail promise` behind `lockProject`. Python: one per-project lock. Page: only if it still merges (see 1.2). |
| `lockProject` | 2446-2451 | both | Runs `fn` after every earlier locked change to the same project in this tab. Python: the store's per-project lock. Page: keep only under storage.md Option A. |
| `jobsUiQ` | 2674 (used 2676-2677) | page | "A jobs-UI render is already scheduled" flag of `scheduleJobsUi`. |
| `zAcc` | 3242 (used 3243, 3270) | page | Zoom factor accumulated between animation frames by `zoomBy`. |
| `touchPts` | 3251 (used 3254-3270) | page | Active touch pointers on `#mapWrap`, used for pinch zoom. |
| `lastW` | 3348-3349 | page | Last `#mapWrap` width the live map was redrawn for. |
| `ro` | 3349-3350 | page | `ResizeObserver` on `#mapWrap` that redraws the live map when its width changes. |
| `nameW` | 3351-3352 | page | Last width of the `#pname` textarea; its anonymous `ResizeObserver` re-fits the name's height. |

### 1.1 `jobsBcT` (2328-2329) - drop

```js
let jobsBcT = null, jobsBcBig = false;
const jobsChanged = (big = true) => { jobsBcBig = jobsBcBig || big; clearTimeout(jobsBcT); jobsBcT = setTimeout(() => { const b = jobsBcBig; jobsBcBig = false; bcPost({ t: 'jobs', big: b }); }, 100); };
```
* Trailing-edge debounce, 100 ms: a burst of calls gives one BroadcastChannel message `{t:'jobs', big, from: TAB}`;
  `big` is OR-ed over the burst (`true` = status/order/command change, `false` = progress or checkpoint only).
  `jobsChanged()` with no argument and `dropJobs(...).then(jobsChanged)` (2564, 2572: called with `undefined`) both mean
  `big = true`.
* Callers: `touch` after a persisted save (2335), `ctx.save` (2407, `false`), `enqueue` follower path (2375), `jobCmd`
  remove/clear/pause/conc (2564, 2572, 2574), `lead()` (2608).
* Receivers (2621): re-read `cbm:qpaused`/`cbm:qconc` from localStorage, `reloadJobs()`, `scheduleJobsUi(m.big !== false)`,
  `pump()`.
* Behaviour provided: every tab's queue display stays live, and only status/order changes (not progress ticks)
  re-render the hero tiles, Sources/Scores tabs and the empty map.
* Python replacement: the server's `jobs` event (queue.md §14.2) with the same `big` flag, coalesced ~100 ms for big
  changes and throttled for progress; it must carry `paused` and `conc` (they used to travel through localStorage).

### 1.2 `pLocks` (2445) and `lockProject(pid, fn)` (2446-2451) - both

```js
const pLocks = new Map();
function lockProject(pid, fn) {
  const run = (pLocks.get(pid) || Promise.resolve()).then(fn);
  const tail = run.catch(() => { }); pLocks.set(pid, tail);
  tail.then(() => { if (pLocks.get(pid) === tail) pLocks.delete(pid); });
  return run;
}
```
* Per-project FIFO mutex inside one tab. The caller gets `fn`'s result or rejection; a failure does not break the chain
  (`tail` swallows it). The map entry is removed when the last tail settles (no leak).
* Users: `withProject` (2454: apply a job result, open or not), `externalProjectChange` (2617: merge another tab's save),
  `openProject` (3054: load + set merge base, so a job result cannot land between reading and opening).
  `getProject` (2440) only waits for the current tail (`await pLocks.get(pid)`) before reading a project that is not
  open; it does not take the lock.
* `deleteProject` does NOT use it (it relies on `saveChain` and the `gone` check inside the IndexedDB transaction).
* Behaviour provided: within a tab, job writes, merges of other tabs' saves and opening a project never interleave.
  Across tabs, IndexedDB transactions did that job.
* Python: a per-project lock (asyncio or threading) around every read-modify-write of a project file: page edits,
  job results (`ProjectStore.update`), import, undo, **and delete** (so a job write waiting on the lock then sees the
  project gone and fails with `gone`). A plain `GET` must return a consistent copy (atomic file replace is enough).
* Page: under storage.md Option A (page merges) keep `lockProject` to order `openProject` against `syncLive`. Under the
  operations design (core.md, dialogs.md) the page applies no merges and no job writes, so it can drop `pLocks` and rely
  on `rev` ordering of responses and events instead (ignore anything older than the `rev` it holds).

### 1.3 `jobsUiQ` (2674-2679) - page

```js
let jobsUiQ = false, jobsUiBig = false, jobsSig = '';
function scheduleJobsUi(big) {
  jobsUiBig = jobsUiBig || !!big; if (jobsUiQ) return; jobsUiQ = true;
  const go = () => { if (!jobsUiQ) return; jobsUiQ = false; const b = jobsUiBig; jobsUiBig = false; renderJobsUi(); if (b && P) { renderHero(); if (ui.tab === 'sources' || ui.tab === 'scores') keepFocus(renderTab); if (!mapReady()) keepFocus(drawMap); } };
  requestAnimationFrame(go); setTimeout(go, 250);   // rAF pauses in background tabs
}
```
* `jobsUiQ` is true while a render is pending; the first of rAF or the 250 ms timer runs it, the second finds the flag
  cleared and does nothing. `jobsUiBig` ORs `big` over the coalesced calls; `jobsSig` (2696) is the last `#jpList` HTML,
  so an unchanged panel is not re-set (keeps focus and scroll); `openJobs` clears it to force a refresh.
* Page keeps all three. Input changes from `touch`/BroadcastChannel to the server's `jobs` events (and the 1 s tick for
  the time-dependent texts, 2712).

### 1.4 `zAcc` (3242-3243) - page

```js
let zAcc = 1, zAx = null, zRaf = 0;
const zoomBy = (f, x) => { zAcc *= f; zAx = x; if (!zRaf) zRaf = requestAnimationFrame(() => { zRaf = 0; const t = clamp(ui.zoom * zAcc, ZMIN, ZMAX); zoomTo(t, zAx); zAcc = t / ui.zoom; }); };
```
* Wheel and pinch steps multiply into `zAcc`; once per frame the target `t = clamp(ui.zoom * zAcc, 0.5, 12)` is applied
  around the last pointer x. `zoomTo` rounds to 3 decimals and ignores changes below 1e-4, so afterwards
  `zAcc = t / ui.zoom` keeps whatever was not applied (many tiny wheel steps still add up), and a clamped zoom discards
  the excess (`t` is the clamped value). The pinch handler sets `zAcc = 1` before each move (3270) because its factor is
  absolute (relative to the zoom at pinch start).
* No Python involvement: zoom is per tab; the export endpoint takes `zoom` as a parameter (map.md §5.2).

### 1.5 `touchPts` (3251-3270) - page

* `Map<pointerId, {x, y}>` of touch pointers that went down on `#mapWrap` (3254). When the second touch lands and
  `mapReady()`: `pinch = {d: distance || 1, z: ui.zoom}` (3255). On `pointermove` of a tracked touch: update its point;
  with a pinch and exactly two points, `zAcc = 1; zoomBy(pinch.z * d / pinch.d / ui.zoom, midpointX)` (3270).
  `endPtr` (3261-3264, `pointerup`/`pointercancel`) deletes the pointer and clears `pinch` below two points.
* Touch pointers never start a drag-pan and never show the tooltip (3278). One-finger panning is native
  (`touch-action: pan-x pan-y`, CSS line 208).
* Page only.

### 1.6 `lastW` (3348) and `ro` (3349-3350) - page

```js
let lastW = 0;
const ro = new ResizeObserver(() => { const w = $('#mapWrap').clientWidth; if (P && Math.abs(w - lastW) > 4) { lastW = w; drawMap(); } });
ro.observe($('#mapWrap'));
```
* The live map is laid out for the wrapper width (`mapSVG(false, wrap.clientWidth - 2)`, 2054), so a width change of
  more than 4 px redraws it. Height changes, and width jitter of 4 px or less (scrollbars appearing), do not.
  `lastW` is only updated here, not by other `drawMap` calls; the observer's first callback (on `observe`) sets it.
* Page only. Python's export uses the fixed width 1280 and never sees the window width.

### 1.7 `nameW` (3351-3352) - page

```js
let nameW = 0;   // the title box wraps differently when the header layout changes width
new ResizeObserver(() => { const w = $('#pname').clientWidth; if (w && w !== nameW) { nameW = w; fitName(); } }).observe($('#pname'));
```
* `fitName` (1843) sets the project-name textarea's height to its `scrollHeight`. A new width (breakpoints at 900 and
  600 px, window resizes) changes the wrapping, so the height is re-fitted. Width 0 (hidden) is ignored. Together with
  `document.fonts.ready` (3353), which re-fits once Overpass has loaded.
* Page only.

Counts: python 0, page 6, both 2, drop 1.

---------------------------------------------------------------------------------------------------------------------

## 2. Gaps

Ordered by how much they block the port. "Contradiction" = two specs say different things; "missing" = no spec covers
a behaviour the source has.

### 2.1 Contradictions that must be settled first

**G1. How edits reach Python (and therefore where undo, ids, timestamps and merge live).**
* storage.md §0/§4.6 recommends Option A: the page mutates its own copy and `PUT`s the whole `serialize(P)` with `ifRev`;
  on 409 the page merges with `rebaseLive`; undo stays in the page with `rebaseUndo`. It classifies `pbase`, `mkBase`,
  `hv`, `rebaseLive`, `rebaseUndo`, `queueSave`, `flushSave`, `saveNow` as **page**.
* core.md §1/§6.5/§10, dialogs.md §5, tabs.md §5-6, map.md §8 item 8, exports.md §6 item 4, quickscore.md §7 item 5 all assume discrete
  **operations** applied by Python (rename, toggle lane, add/edit/copy/remove fanfic, save/delete beat, new project,
  undo), with undo in Python per client, ids (`rid`) and timestamps (`nowIso`) minted by Python, and server-side
  materialization of the example. core.md classifies `snapshot`, `pushUndo`, `undo`, `materialize`, `rid`, `nowIso` as
  **python** and says the page no longer needs `hashStr` (storage.md's page-side `hv` uses it).
* dialogs.md §12 q2 names the conflict; nobody resolves it. The user's decision ("the web page becomes a display that
  shows results and sends edits to the Python program"; Python owns the rules) fits the operations design: with Option A
  the beat-edit rules (`saveBeat`, `deleteBeat`, `fixOmitted`), story creation, materialization and undo would stay in
  page JavaScript. If operations are chosen, storage.md §4 (three-way merge), §4.6, §6.1 (600 ms debounce), invariants
  I5/I8/I9 and risks R2/R5 no longer apply to the page; the merge rules survive only as the specification of the
  behaviour to keep (several tabs never lose each other's edits), and `ProjectStore.put(if_rev)` is not needed by the
  page. Every reclassification follows from this one choice.

**G2. Who materializes the example when a job is queued on it.** queue.md §10.1 step 3: "the page must create/store
the project (storage API) and get its id before enqueueing". core.md §4.5, dialogs.md §5 and tabs.md §5: an enqueue (or
any op) addressed to pid `example` makes Python materialize it and return the new pid. Pick one; the bulk enqueue
(`queueall` on the example, 3227-3228) and its response (`{n, jobs}` in queue.md §14.3 has no `pid`) depend on it.

**G3. Whether the page receives story texts.** tabs.md §6.1 (`words`, `hasText`, text on demand; still open as §13 q3),
dialogs.md §9 item 5 (per-story fetch for the edit dialog, or included) and map.md §8 item 1 (texts not needed) versus
core.md §10 item 2 ("the full project (all stories with `text`, `an`, `al`)") and storage.md §11 items 2-3 (`GET`
returns the stored record with texts; `PUT` sends `serialize(P)` with texts; `rebaseLive` merges `text`). Follows from G1. If texts
are not sent, `openStoryDlg('edit')` (2783-2797, synchronous today: `$('#dsText').value = s.text`) must wait for the
fetch, and `queueall`'s `x.text.trim()` filter (3227) and Sources' word counts need `hasText`/`words`.

**G4. Error envelope, status codes and code names differ.**
* Envelope: exports.md §2.10 and §6 item 1 `{code, message}` (queue.md §15 item 4 also says "a refusal `{code,
  message}`"); server.md (`sendError`), storage.md §11 item 11, queue.md §14.3, dialogs.md §5 `{error: {code, message}}`.
* Missing project/story: storage.md `gone` 410 (PUT) and 404 (GET, "page treats as gone"); exports.md `gone` 404;
  dialogs.md `gone` 410 plus a separate `not_found`; queue.md `gone` 404 for a missing story on enqueue.
* Beat-dialog staleness: core.md §10 item 3 `stale_dialog`; dialogs.md §5.5 `stale` (409). 409 is also storage's
  `conflict` and exports' `not_analysed`.
* Dropped `claude` engine on enqueue: queue.md §10.1 `bad_engine`; llm.md §16 item 3 "rejects" it (no code).

**G5. Push channel.** storage.md §11 item 5 proposes SSE `GET /api/events`; server.md §2, §18 item 5 and §19 item 18
say `EventSource`
cannot send the `X-CBM` header that every `/api/*` route requires, so use fetch-streamed NDJSON (with pings) or exempt
the route. Event vocabularies also differ: storage `project {pid, rev, name, updated, nf}` / `{pid, deleted: true}`;
core `project {pid, rev, deleted?, storiesChanged?}` plus "projects list changed"; queue `jobs {big, ...snapshot}` and
`jobEnded {job, outcome}`; tabs "engine status changed" and "story re-analysed" (core/server poll the engine config
every 60 s instead). One list of events with exact payloads is needed.

**G6. Route names for the same call.** Enqueue: queue.md `POST /api/projects/{pid}/jobs {kind, sid, eng?, model?, deep?}`
vs dialogs.md §9 item 8 `POST /api/jobs {kind, pid, sid, eng, model, deep, remember, quiet}` (only dialogs has `remember`, which
the story and run dialogs need, 2819/2930). Other projects' fanfics: storage.md §11 item 6 `GET /api/fanfics?exclude={pid}` vs
dialogs.md §9 item 6 `GET /api/projects/{pid}/other-fanfics` (and storage leaves "who appends the example's fanfics" open while
dialogs says Python). Export: storage.md §11 item 9 `GET /api/projects/{pid}/export` (JSON only) vs
exports.md §2.10/§6 item 1 `GET /api/projects/{pid}/export/{kind}?zoom=&fic=&date=`.

**G7. Shapes of derived data the display reads.**
* Per-story job state: queue.md §14.1 `storyStatus["<pid>/<sid>"] = {pending: jobId|null, lastFailed: jobId|null}`;
  tabs.md §6.4 `jobs[sid] = {pending: {id, kind, status, eng, model, step, error, stitle}|null, lastFailed: {kind,
  error}|null}`; map.md §8 item 4 `{status, kind, step, error, eng, model}` plus the last failed one.
* Score `div`: core.md and tabs.md send the canon event id; map.md §8 item 2 `{id, title}`; quickscore.md §10 q6 open.
* Scores at all: llm.md §16 item 5 says "the page derives scores/map from them (scoring area)"; quickscore.md §1/§7,
  tabs.md §4 and map.md §6.1 say Python sends scores and the page never computes them (`computeAll` python, `SC` a
  page copy). llm.md is the odd one out.

**G8. Default engine and model.** Open in llm.md §17 q1, queue.md §19 q3, dialogs.md §12 q1, tabs.md §13 q4, core.md §12 q1,
but other text already depends on an answer: queue.md §14.3 lets `eng` be omitted ("the server's default engine");
dialogs.md §5.4 has Python's `copy_fanfic` queue the follow-up comparison with `defEng()`/`defModel()` (2846). If the
preferences stay in page localStorage (`cbm:engine`, `cbm:model:<eng>`), the page must send `eng`/`model` with the copy
op and with every enqueue, and Python can have no default of its own. The bulk toast (3229) also needs the default on
the page.

### 2.2 Behaviour no spec covers

**G9. Ordering of a tab's edit requests, and the example-materialization race.** Today every edit is synchronous on
the page (`mutate` applies, `materialize` changes `P.id` at once) and saves run one at a time (`saveChain`, storage I9).
With HTTP operations, two quick edits from one tab (rename then lane toggle; save beat then delete beat; Ctrl+Z
pressed while an edit is in flight) can reach the server out of order, and two ops sent to pid `example` before the
first answer arrives would create **two** projects (lane toggle and rename also materialize, core.md §4.4; dialogs.md §5
lists only the dialog ops). The `queueall` page loop on the example (3228) is the same race. Needed: a per-tab serial
request queue (each op waits for the previous answer and uses the pid it returned), or a client-supplied
materialization/idempotency key.

**G10. What the page shows between sending an edit and getting the answer.** Today the change, the recomputed scores
and the re-render are immediate (`mutate` -> `render` -> `computeAll`). No spec says whether the page applies edits
optimistically (it would need the rules and scoring in JS again) or waits for the server's new project + scores (then:
pending state, double-submit protection, which controls are disabled, what happens to `ui.sel` for a new beat until the
answer carries its id).

**G11. The Python program not answering.** Today the page keeps unsaved edits in memory, shows "Save failed: …" and
retries on the next edit or flush; it also works with no server at all (quick engine + IndexedDB). With operations, a
failed request loses the edit unless the page queues and retries it. Not specified anywhere: retry/outbox policy,
status-line text, event-stream reconnect and full resync after reconnect (project with `rev`, job list, project list,
engine config), and what the job panel shows meanwhile. storage.md §7 has one sentence; server.md §2 and dialogs.md
§7.2 mention the "server off" state only for engines.

**G12. Undo details that core.md §6.5's field-level rule does not reproduce.**
* `ficIds` (`rebaseUndo` step 4, 903-904): today an undo restores this tab's order but keeps fanfics other tabs added
  and re-adds orphan fanfics. A plain "restore only if current == after" rule on the whole `ficIds` list would refuse
  to restore it when another tab added a fanfic, so undoing "Remove fanfic" would bring the story back without its
  lane (orphan). Needs the special case.
* Today's undo restores the **whole snapshot** (1172-1174): in the same tab it also reverts later lane toggles (which
  record no undo step) and, for the first edit of the example, resets `created` to the example's `T0`. Field-level undo
  would keep both. Decide and record (probably keep the field-level behaviour as a deliberate fix).
* "Undone" is always toasted today; with field-level undo a step can restore nothing (all fields changed elsewhere).
  Decide the toast.
* Lifetime of a client's stack: today it dies with the tab (and on reload). A `sessionStorage` client id would make it
  survive a reload (a behaviour change); a per-load id needs server-side cleanup of stacks of closed tabs (size: 20
  steps per client and project, each possibly holding whole `an`/`text` values).

**G13. Data the page needs from project events.** `rebaseLive` (926-929) clears `ui.sel` when the selected beat's story
changed in **any** field (title or text too, not only `an`) and clears `ui.fic` when that story was removed;
`beatDlgStale` (2874-2882) refuses a beat edit when `an` of the story or of the original was replaced. Without object
identity the page needs, per changed project, the list of changed story ids and a per-story `an` fingerprint
(dialogs.md §5.5 and §9 item 7 `anFp`). storage.md's event (`{pid, rev, name, updated, nf}`) and core.md's project
payload (§10 item 2) do not include `anFp`; core's `storiesChanged` (§10 item 8) is marked optional.

**G14. Migration of existing work.** Projects (and queued jobs) of the current version live in IndexedDB
`canon-beat-mapper` of the browser origin (normally `http://localhost:8787`, the same origin the Python server will
use) or in a claude.ai account. Only storage.md §14 q4 raises it, as a question. Without a plan, a user who upgrades
sees an empty project list. Options: a one-time "import projects from this browser" step in the new page (read the old
`projects` store, POST each record through the import route, keep ids when free), and project files for claude.ai
projects.

**G15. Dropped capability not stated as dropped.** Today the page runs with no server: opened from `file://` or on
claude.ai it stores projects in the browser or the account and analyses with the quick engine (or Claude on
claude.ai). In the Python design the page cannot even show the example without the program (if Python owns
`makeSample`). Only server.md §20 q11 asks. The README and the page's offline texts need a decision.

**G16. Clock skew in job times.** `elapsed()` (2636) subtracts server `started`/`finished` from the page's
`Date.now()`; queue.md §14.1 sends the server `now` only for `retryAt` countdowns. Use it for `elapsed` too (harmless
on localhost, wrong when the page is opened from another machine through `ALLOWED_HOSTS`).

### 2.3 Smaller items

* **Wording not on any change list**: `errMsg` `unreachable` for the API engine, "Could not reach the Claude API or the
  local server." (2289), mentions a separate local server; with Python owning the provider calls it should drop "or the
  local server". (exports.md §4.8, tabs.md W1-W3 and dialogs.md list the other texts.)
* **Classification differences that are harmless but should be aligned**: `ZMIN`/`ZMAX` page (core.md) vs both
  (map.md); `lockProject` page (storage.md §9) vs both (queue.md); `REL`/`CST` labels "Python source of truth" (core,
  tabs) while the page keeps identical copies: add one shared parity test for `FNS`, `REL`, `CST`, `EFFORTS`, `ENG`
  labels and the scoring numbers quoted in `howHtml` and the Markdown "Method" line.
* **dialogs.md §5 materialization list** omits rename and lane toggle (core.md §4.4 includes them: every `mutate`
  materializes, lane toggle included).
* **Delete needs the project lock in Python** (see 1.2): the JS delete does not take `lockProject`, so storage.md §10's
  "every mutating call takes the lock" must explicitly include delete, so a job write queued behind it fails with
  `gone` and never re-creates the file.
