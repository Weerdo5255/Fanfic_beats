# Spec: analysis job queue and queue display (index.html lines 2273-2719, plus queue callers)

Source: `/home/user/fanfic_fix2/index.html` (read-only). Line numbers below are from that file.
Sibling specs this one leans on: `storage.md` (ProjectStore, `project` events, merge), `llm.md` (`ctx`, `llmExtract`,
`llmAlign`, error codes), `quickscore.md` (`quickExtract`, `quickAlign`).

---------------------------------------------------------------------------------------------------------------------

## 0. Summary of the Python design for this area

* One `JobQueue` object lives in the Python server process and is the only runner. It replaces the browser's
  IndexedDB `jobs` store + `navigator.locks('cbm-queue')` leader election + BroadcastChannel `cbm-jobs`.
* The queue is **global** (all projects), ordered by an integer `ord`, persisted on disk (one JSON file per job plus a
  small queue-settings file), loaded at start-up before the server accepts requests. Jobs that were `running` when the
  process stopped are put back to `queued` with `attempts - 1` and resume from their checkpoint.
* Jobs read projects from and write results into the `ProjectStore` (storage.md §5, §10) under the per-project lock,
  touching only the fields listed in §8. Every write is a `project` event; every queue change is a `jobs` event.
* The page keeps all queue **display** code (pill, panel, rows, story job lines, tiles text) and sends commands
  (enqueue, cancel, retry, now, remove, up, down, clear, pause, conc, cancel-where) to Python.
* The browser behaviours that must survive (now provided by the single server process):
  - jobs keep running when every page is closed or reloaded, and survive a restart of the program (from the last
    checkpoint);
  - several pages (tabs) see the same queue live and can all send commands;
  - a job result written into a project never loses an edit another page made to other fields of that project, and a
    page's later save never wipes a job result (storage.md §4/§5).

---------------------------------------------------------------------------------------------------------------------

## 1. Inventory and classification

Legend: **python** = moves to Python; **page** = stays in the page JS; **both** = needed on both sides (source of truth
named); **drop** = not needed (behaviour and replacement named).

| Name | Lines | Class | Notes |
|---|---|---|---|
| `errMsg(e, eng)` | 2276-2308 | python | builds the user-facing `job.error` string stored in the job record (§9.2). The page only shows `job.error`. |
| `Q` (queue state) | 2309 | python | `jobs, paused, conc, running, seq` move to `JobQueue`; `db, leader, ready, unsaved` drop (see §11). |
| `qLoaded` / `Q.loaded` | 2310 | drop | `enqueue` awaited it so no job was added before stored jobs were read. Python loads jobs before serving HTTP. |
| `UNFIN` | 2311 | both | `{'queued','running','waiting'}`. Python is the source of truth; page needs the same set for display. |
| `jobLive(j)` | 2312 | both | `status in UNFIN`. Python source of truth; page copy for display filters. |
| `jobById(id)` | 2313 | both | lookup; page looks up in its latest snapshot. |
| `jobCmp(a,b)` | 2314 | python | order: `ord` ascending, then `id` string compare. Page receives the list already sorted. |
| `sortJobs()` | 2315 | python | sorts the whole list (finished jobs included) in place. |
| `pendingJob(pid,sid)` | 2316 | both | first live job for that text (any kind). Python source of truth (used by bulk enqueue, storyStatus); page uses server-computed `storyStatus` (§14.3) or the same 1-liner on the snapshot. |
| `lastFailed(pid,sid,since)` | 2318-2323 | python | latest unresolved failure on a text; server sends it in `storyStatus` (§14.3). |
| `jobStore(mode,fn)` | 2324 | drop | IndexedDB access to the `jobs` object store. Replaced by job files on disk (§11). |
| `saveJob(j)` | 2325 | python | persist one job record (deep copy); errors swallowed. Python: atomic write of `jobs/<id>.json`. |
| `dropJobs(ids)` | 2326 | python | delete job records; errors swallowed. Python: unlink job files. |
| `jobsBcT`, `jobsBcBig` | 2328 | drop | debounce state of `jobsChanged`; Python event throttle replaces it (§14.2). |
| `jobsChanged(big)` | 2329 | python | "tell other tabs the jobs changed" (BroadcastChannel, 100 ms debounce, `big` OR-ed). Python: publish a `jobs` event to every page (§14.2). |
| `saveTimers` | 2330 | python | per-job progress-persist timers. |
| `touch(j, big)` | 2332-2337 | python | a job changed: refresh UI (page part: `scheduleJobsUi`) + persist (now if `big`, else at most every 1.2 s) + notify. |
| `blockedBy(j)` | 2339 | python | dependency rule (§6). Server also sends the result per job as `blockedBy` (§14.1). |
| `setOrder(list)` | 2341-2345 | python | renumber `ord`s so the given live order is strictly increasing (§5.3). |
| `addJob(f)` | 2347-2353 | python | create job record or return the queued duplicate (§2, §7). |
| `enqueue(kind,sid,o)` | 2355-2381 | both | page: flush edits first, materialize the example, pick defaults, toasts. Python: validation, dedup, add, pump, `ahead` count (§10.1). |
| `pumpT` | 2383 | python | wake-up timer for `waiting` jobs. |
| `pump()` | 2384-2397 | python | starts runnable jobs (§10.3). |
| `jobCtx(j, signal)` | 2398-2410 | python | progress/checkpoint interface handed to the engines (§10.4; llm.md §2). |
| `runJob(j)` | 2411-2436 | python | one attempt: status, retries, errors (§10.5). Toasts move to the page via events. |
| `getProject(pid)` | 2438-2443 | python | read the job's project. Python: `ProjectStore.get(pid)`. |
| `pLocks`, `lockProject(pid,fn)` | 2445-2451 | both | per-project mutex. Python: per-project lock around every store read-modify-write (storage.md §10). Page keeps its own copy for `openProject`/`syncLive` ordering (storage.md §9). |
| `withProject(pid, fn)` | 2453-2487 | python | apply a job result to a project, resolve only once stored. Python: `ProjectStore.update(pid, fn)` (storage.md §5.1). The open-tab undo/revert branch: see §8.4 and open question 1. |
| `snap(an)` | 2488 | python | deep copy (`copy.deepcopy` / JSON round trip). |
| `jobAnalyse(j, ctx)` | 2489-2535 | python | analysis job, then the comparison step (§10.6). |
| `jobCompare` | 2536 | python | `= alignJob`. |
| `alignJob(j, ctx)` | 2537-2551 | python | comparison (§10.7). |
| `jobCmd(op,id,arg)` | 2553-2576 | both | page sends the command; Python executes it (§10.8). `open` is page-only. |
| `reloadJobs()` | 2577-2583 | drop | followers re-read the IDB store; leader took only new records. One process now: no reload. |
| `lateCmds` | 2584, 2603-2606, 2624-2627 | drop | commands heard while the leader tab was closing were replayed by the next leader (5 s window; `up`/`down` not kept; `retry` of a job now `done` skipped). Single process: commands are executed directly; a command sent while the server is down fails visibly in the page. |
| `initQueue()` | 2585-2613 | python | start-up: load jobs, recover `running` jobs, read `paused`/`conc`, then pump (§10.9). Leader election dropped. |
| `externalProjectChange(pid)` | 2615-2618 | page | on another writer's save: refresh project list, merge if open. Driven by the server `project` event (storage.md). |
| `bc.onmessage` | 2619-2630 | drop | BroadcastChannel handler (`jobs`, `cmd`, `project`). Replaced by the page's event-stream handler (§14.2). |
| `JST` | 2633 | page | status labels. |
| `jobTitle(j, ing)` | 2634 | page | row/pill title. |
| `dur(ms)` | 2635 | page | duration text. |
| `elapsed(j)` | 2636 | page | run time text. |
| `jobDyn(j)` | 2637-2644 | page | live status line per job (needs `blockedBy`, `resumable`, `paused` from Python). |
| `storyJobText(sid)` | 2645-2651 | page | job line under a story card / empty map (needs `storyStatus`). |
| `jbtn(op,j,label,aria)` | 2652 | page | row button HTML. |
| `jobRow(j, lv)` | 2653-2666 | page | one row of the panel. |
| `keepFocus(fn)` | 2668-2673 | page | re-render keeping focus on the equivalent control. |
| `jobsUiQ`, `jobsUiBig`, `jobsSig` | 2674 | page | render coalescing state / last panel HTML. |
| `scheduleJobsUi(big)` | 2675-2679 | page | coalesced UI refresh (rAF or 250 ms). |
| `renderJobsUi()` | 2680-2702 | page | badge, pill, panel. |
| `updJobDyn()` | 2703-2711 | page | refresh the time-dependent texts. |
| 1-second tick `setInterval(...)` | 2712 | page | runs `updJobDyn` while a job is `running`/`waiting`. |
| `openJobs(on)` | 2713-2717 | page | open/close the panel, focus handling. |
| `TRANSIENT` | 1267 (LLM area) | python | `{'rate_limited','overloaded','timeout','unreachable','api_error'}`; used by `runJob`. |
| queue control listeners | 3296-3303 | page | `#jobStop`, `#jobOpen`, `#bJobs`, `#jpClose`, `#jpPause`, `#jpConc`, `#jpClear`, Escape in panel. Now call the Python API. |
| `data-jact` click branch | 3216 | page | row buttons -> `jobCmd`, `open` -> `openJobs(false); openProject(j.pid)`. |
| `queueall` / `realignall` branch | 3225-3230 | both | page button; Python does the loop (bulk endpoint, §10.2). |
| `beforeunload` guard | 3320 | drop | warned before closing a tab whose queue lived only in memory (`!Q.db && live jobs`). Python queue does not depend on the page. |

---------------------------------------------------------------------------------------------------------------------

## 2. The job record (exact shape)

Created by `addJob` (2350). All fields are persisted. JSON field names must be kept (the page reads them).

| Field | Type / values | Initial | Written by | Meaning |
|---|---|---|---|---|
| `id` | `'j' + rid()` | | addJob | `rid()` (464) = 7 random base-36 chars + last 4 chars of `Date.now()` in base 36. Any unique ASCII id with prefix `j` is fine; it is the `ord` tie-breaker (string compare). |
| `kind` | `'analyse'` \| `'compare'` | | addJob | |
| `pid` | project id | | addJob | the queue is global; every job names its project |
| `pname` | string | project name at enqueue | addJob; jobAnalyse 2510 (`info.pname \|\| j.pname`) | shown in the row |
| `sid` | story id | | addJob | the text analysed / the fanfic compared |
| `stitle` | string | story title at enqueue | addJob; refreshed when the job reads the story (2496, 2542) | shown everywhere |
| `role` | `'original'` \| `'fanfic'` | story role at enqueue | addJob | used by jobAnalyse 2526 (`j.role === 'original'`) |
| `oid` | story id | `project.originalId` at enqueue | addJob | the original this job depends on (blockedBy for compare; 2527 for analyse) |
| `eng` | `'api'` \| `'ollama'` \| `'quick'` (`'claude'` in the browser only) | | addJob | engine |
| `model` | string, `''` = server default | `f.model \|\| ''` | addJob | requested model (server engines only; `''` for quick) |
| `deep` | bool | `!!f.deep` | addJob | deep read (never true for quick; always false for auto-queued compares) |
| `status` | `'queued'`\|`'running'`\|`'waiting'`\|`'done'`\|`'failed'`\|`'cancelled'` | `'queued'` | §3 | |
| `ord` | integer | `f.ord ?? Date.now()*1000 + (Q.seq++ % 1000)` | addJob, setOrder, jobCmd up/down | sort key (§5) |
| `created` | ISO string | `nowIso()` | addJob | |
| `started` | ISO \| null | null | runJob (`j.started \|\| nowIso()`: first start only); jobCmd retry resets to null | elapsed time counts from here, **across transient waits** |
| `finished` | ISO \| null | null | runJob end when not live; jobCmd cancel (queued/waiting); jobCmd retry resets to null | |
| `step` | string | `''` | runJob (`'Starting…'`/`'Resuming…'`), ctx.step, cleared on done; set `''` on start-up recovery | main progress line |
| `sub` | string | `''` | ctx.sub; cleared by step/start/done; cleared by chars/started when it starts with `Waiting` | second progress line |
| `prog` | `{i, n}` \| null | null | ctx.prog; null on done | progress bar `i/n` (NOT reset at start of an attempt) |
| `chars` | int | 0 | ctx.chars; 0 at start and on each step | characters of reply streamed so far |
| `error` | string \| null | null | runJob (errMsg) on waiting/failed; null at start of each attempt; null on retry | user text |
| `errCode` | string \| null | null | runJob: `c` (waiting) or `c \|\| 'error'` (failed); null at start; null on retry | |
| `note` | string | `''` | jobAnalyse/alignJob (§10.6/10.7); `''` on retry cmd (NOT at the start of an attempt) | appended to the done text and toast |
| `attempts` | int | 0 | runJob `++` at each start; start-up recovery `max(0, attempts-1)`; retry cmd -> 0 | |
| `retryAt` | int epoch ms | 0 | runJob (waiting); 0 at start; `now` cmd -> 0; retry cmd -> 0 | when a `waiting` job may run again |
| `cp` | object \| null | null | ctx.save (`j.cp = ctx.cp`); null after the analysis is stored (2510) and on done | checkpoint (llm.md §10.4, §11.3). Kept on cancel, failure and manual retry. Can be large. |
| `phase` | `''` \| `'align'` | `''` | jobAnalyse 2510 (after the analysis is stored); never cleared (not even on done or retry) | an analysis job whose analysis is stored and that is now (or next) comparing |
| `usage` | `{input, output}` \| null | null | ctx.usage (accumulates; never reset, so retries add up) | token totals |
| `modelUsed` | string | `''` | ctx.started (model the provider reported); never reset | shown instead of `model` in the row |

Python additions (not persisted, or derived): `blockedBy`, `resumable` (= `bool(cp) or phase != ''`) are computed when
sending to pages (§14.1). `cp` is **never** sent to pages.

Timestamps: `nowIso()` (468) = JS `new Date().toISOString()` = `YYYY-MM-DDTHH:MM:SS.mmmZ` (UTC, exactly 3 fraction
digits, `Z`). Python must produce the identical format: values are compared as strings with each other and with
`story.analyzedAt` / `story.textEdited` that are already stored in projects (`lastFailed`, the "edited" warning 2259).
`retryAt` is epoch **milliseconds** (int).

---------------------------------------------------------------------------------------------------------------------

## 3. Status values and transitions

`UNFIN`/live = `queued`, `running`, `waiting`. Finished = `done`, `failed`, `cancelled`.

```
            addJob                      pump (not paused, not blocked, slot free)
 (none) ───────────► queued ─────────────────────────────────────────────► running
                       ▲  ▲                                                  │
     retry cmd         │  │ start-up recovery (was running; attempts-1)      │ runJob ends:
 (done/failed/         │  └──────────────────────────────────────────────────┤  success            -> done
  cancelled)           │                                                     │  aborted/cancelled  -> cancelled
                       │                 pump when retryAt <= now            │  transient, attempts<=3 -> waiting
                       │        waiting ─────────────────────────► running ◄─┘  otherwise          -> failed
                       │          │  ▲ retryAt=0 by `now` cmd
   cancel cmd: queued/waiting -> cancelled (finished=now) ; running -> abort -> cancelled (via runJob)
   remove cmd: any status except running -> deleted ; clear cmd: every finished job -> deleted
```

* `finished` is set when a job leaves the live set (`runJob` 2433, cancel 2560). A `waiting` job has `finished = null`.
* A `waiting` job counts as live: it blocks later jobs on the same text, shows in the badge, and keeps its `error`.

---------------------------------------------------------------------------------------------------------------------

## 4. Constants

| Constant | Value | Where |
|---|---|---|
| Statuses live | `queued, running, waiting` | 2311 |
| `TRANSIENT` | `rate_limited, overloaded, timeout, unreachable, api_error` | 1267 |
| Retry delays | `[30_000, 120_000, 300_000]` ms indexed by `attempts - 1` | 2425 |
| Max attempts | 4 (3 waits); display "attempt N of 4" | 2424, 2639 |
| Non-retried `api_error` | `status` truthy and `< 500` and not `408`/`409` | 2424 |
| Concurrency `conc` | int 1..3, default 1; applies to non-quick jobs only | 2309, 2393, 2555 |
| Progress persist throttle | 1200 ms per job | 2336 |
| Cross-tab notify debounce | 100 ms | 2329 |
| Pump wake | `max(300, retryAt - now + 50)` ms | 2396 |
| UI coalescing | next animation frame or 250 ms, whichever first | 2678 |
| Display tick | 1000 ms while any job is running/waiting | 2712 |
| Quick-engine yield | 20 ms sleep before quick work (lets the page paint; not needed in Python) | 2498, 2544 |
| Persisted settings | `cbm:qpaused` (`'1'`/`'0'`), `cbm:qconc` (string number) in localStorage | 2309, 2554-2555, 2598 |
| Truncations | errMsg extra 180; enqueue toasts 30/32; done toast 36; failed toast 30; jobTitle 44; blocked-by 30; pname in row 40 | |

---------------------------------------------------------------------------------------------------------------------

## 5. Ordering

### 5.1 Sort key
`jobCmp(a, b)` (2314): `a.ord - b.ord`, ties by `id` (`<`/`>` string compare; ids are ASCII so Python `str` compare is
identical). `sortJobs()` sorts **all** jobs (finished ones keep their `ord`, so the panel shows them interleaved in their
original position, not at the end). Python: keep `jobs` sorted by `(ord, id)` after every change of `ord` or insertion.

### 5.2 New `ord`
`Date.now() * 1000 + (Q.seq++ % 1000)` - creation time in ms times 1000 plus a per-process counter mod 1000. Integer
(~1.8e15, below 2^53, safe for the page's JS numbers). Python: `int(time.time()*1000)*1000 + (self.seq % 1000); self.seq += 1`.
An explicit `f.ord` (auto-queued compares) copies another job's `ord`, then `setOrder` separates them.

### 5.3 `setOrder(list)` (2341-2345)
`list` = live jobs in the desired order. Walk it with `prev = -Infinity`: if NOT `j.ord > prev`, set
`j.ord = floor(prev) + 1` and `touch(j, true)`; then `prev = j.ord`. Finally `sortJobs()`. So the first item never
changes; a job inserted after X gets `X.ord + 1`, and any following job whose `ord` is now not greater is pushed up by
one in turn (minimal cascade). Only live jobs are renumbered; finished jobs keep their `ord`.

### 5.4 Where order changes
* insert compares after the original's analysis (§10.6 a) or after the original's last live job (§10.6 b);
* `up`/`down` (§10.8);
* `retry` keeps the old `ord` (a retried old job goes back to its old place, possibly ahead of newer jobs). Keep.

---------------------------------------------------------------------------------------------------------------------

## 6. Dependency rules (`blockedBy`, 2339)

```js
const blockedBy = j => Q.jobs.find(k => k !== j && jobLive(k) && (k.status === 'running' || jobCmp(k, j) < 0)
  && k.pid === j.pid && (k.sid === j.sid || (j.kind === 'compare' && k.sid === j.oid))) || null;
```
A job is blocked by the **first** (in sorted order) other live job `k` of the same project that is either running, or
ahead of it in order, and that is on the same text (`k.sid === j.sid`), or, for a comparison, on the original
(`k.sid === j.oid`).

Consequences to keep:
* Two jobs on one text never run at the same time, and run in queue order (unless the later one is already running).
* A comparison waits for every live job on its original that is ahead of it or running (so an analysis of the original
  queued before it finishes first; it then runs against the new beats - or the old ones if that job failed/was stopped).
* An analysis of a fanfic does NOT wait for the original's analysis; instead, when it reaches its comparison step it
  queues a comparison behind the original's job (§10.6 b).
* An analysis of the original does not wait for comparisons of fanfics (different `sid`); a comparison that is running
  while the original is re-analysed detects it and stores its result marked stale (§10.7).
* `waiting` jobs (even with a future `retryAt`) block. `up`/`down` changes `ord` and therefore who blocks whom.
* `j.oid` is the original's id **at enqueue time**; the comparison itself uses `project.originalId` at run time.

`pendingJob(pid, sid)` (2316): first live job (sorted order) with that `pid` and `sid`, any kind, else null.

---------------------------------------------------------------------------------------------------------------------

## 7. Dedup rules

* `addJob` (2348): an existing job with `status === 'queued'` (only queued - not waiting/running/finished) and equal
  `kind, pid, sid, eng, model, deep` is returned instead (`{job: dup, dup: true}`); nothing else changes. `model` is
  compared after normalising to `''` (`f.model || ''`), `deep` after `!!`. `role`, `oid`, `pname`, `ord` are ignored.
  So: the same analysis can be queued again while one is running or waiting (it then runs after it); a different
  engine/model/deep is never a duplicate.
* `enqueue` non-leader path (2368-2371): same test against the local list (dropped with leadership).
* Original's re-analysis (2515): a fanfic that has **any** live job (other than this one) gets no auto-compare.
* Fanfic analysis (2530): if the auto-compare is a duplicate of a queued compare, nothing is re-ordered but the note
  `it will be compared when the original is done` is still set.
* Bulk "Analyse all not yet analysed" (3227) skips texts that already have a pending job (`pendingJob`), and texts with
  no non-blank text or with an analysis.

---------------------------------------------------------------------------------------------------------------------

## 8. What a job writes into the project, and when

All writes go through `withProject(pid, fn)` -> Python `ProjectStore.update(pid, fn)` under the project lock, against the
**current** stored project (re-read at write time, not the copy read when the job started). `fn` is synchronous and
raises before changing anything if the story is gone. `project.updated = nowIso()`, `rev + 1`, then a `project` event.

### 8.1 Analysis job, step 1 (2501-2509) - once the analysis is computed
On story `t = p.stories[j.sid]` (missing -> `{code:'gone'}`):
* `t.an = an`
* `t.engine = j.eng`
* `t.model = (eng in api/ollama) ? (j.modelUsed || j.model || serverDefaultModel(eng) || null) : null`
  (`srvDefModel`, 1220: the server's configured default model for that provider)
* `t.analyzedAt = readAt` - the time **before** the text was read (2491), not the finish time; a resumed/retried job
  takes a new `readAt` when it reads the text again. (The "text was edited after the last analysis" warning,
  2259, is `textEdited > analyzedAt` by string compare; `textEdited` is NOT touched by the job.)
* if `t.role === 'original'` (current role): for every id in `p.ficIds` whose story has an `al`: `f.al.stale = true`
  (fanfics with no `al` are left alone);
* else: `t.al = null` (its old matches point at beats that no longer exist).
* page side effect today: `ui.sel = null` if the project is open (map selection cleared). Python: the page clears the
  selection when the `project` event shows a changed `an` on the selected story (storage.md `rebaseLive` already does).
* returns `{role: t.role, fics: role==='original' ? [ {id, title} of p.ficIds stories that have an `an` ] : [],
  origReady: !!(original && original.an), pname: p.name}`.

Immediately after: `j.phase = 'align'; j.cp = null; ctx.cp = null; j.pname = info.pname || j.pname;` and the job is
persisted **at once** (2510), so a crash/stop after this point never re-runs the analysis.

### 8.2 Comparison (alignJob, 2546-2550) - once the alignment is computed
On `o2 = p2.stories[p2.originalId]`, `f2 = p2.stories[j.sid]` (missing `f2` -> `gone`):
* if `!o2 || o2.analyzedAt !== oSig || f2.analyzedAt !== fSig` (either text was re-analysed since the comparison read
  them): `al.stale = true` and `j.note = 'one of the texts was re-analysed meanwhile, so compare it again'`;
* `f2.al = al` (stored even when stale). `al.engine` is the job's engine (`'quick'` from quickAlign; `ctx.eng` from
  llmAlign).

### 8.3 Nothing else
Jobs never change `text`, `title`, `author`, `textEdited`, `role`, `ficIds`, `hidden`, `name`.

### 8.4 Failure of the write
Browser: on the open project the write was applied in memory, then saved; if the save failed, each field the job set
that still held the job's value was put back, the undo step removed, and the job failed with `{code:'gone'}` (project
deleted) or `{code:'save_failed', message: <status line text without "Save failed: ">}`. For a project not open:
errors other than `gone`/`cancelled` -> `{code:'save_failed', message: saveErr(e)}` (`saveErr` 1131: quota ->
`'Storage is full. Delete old projects or save a project file.'`, else `e.message || e.code || 'unknown error'`).
Python: the update is atomic (nothing changes on failure); map a missing project/story to `gone`, any write error to
`save_failed` with the `saveErr` text; never leave a half-applied result.

The browser also made the job result **an undo step** (`pushUndo(was)`, 2458) in the tab running the queue when that tab
had the project open. See open question 1.

---------------------------------------------------------------------------------------------------------------------

## 9. Retries and errors

### 9.1 runJob's catch (2421-2432)
`c = e.code`:
1. cancelled: `signal.aborted || c === 'cancelled'` -> `status = 'cancelled'` (error stays null - it was reset at the
   start of the attempt; `cp`/`phase` kept).
2. transient: `c in TRANSIENT && attempts <= 3 && !(c === 'api_error' && e.status && e.status < 500 && e.status !== 408
   && e.status !== 409)` -> `status = 'waiting'`, `retryAt = now + [30 s, 2 min, 5 min][attempts - 1]`,
   `error = errMsg(e, eng)`, `errCode = c`. (`attempts` was incremented at the start, so the first failure waits 30 s.)
   `status` 0/missing counts as retryable.
3. otherwise -> `status = 'failed'`, `error = errMsg(e, eng)`, `errCode = c || 'error'`; unexpected exceptions (no code)
   are logged (`console.error`; Python: log with traceback); toast (page). claude.ai: `not_granted`/`sampling_disabled`
   also switched the Claude engine off (drop).

The LLM provider layer has its own short retries (server.mjs SDK retries, Ollama 2 s/5 s) before an error reaches the
job; keep both layers (llm.md §8).

### 9.2 `errMsg(e, eng)` (2276-2308)
Quoted verbatim in llm.md §6. Rules: `who` = `'Ollama'` (eng ollama) | `'The Claude API'` (eng api) | `'Claude'`
(anything else, incl. quick). Message table per code (llm.md §6). `extra = ' ' + trunc(e.message, 180)` when
`e.message` is a non-empty string and (the code has no entry, or code in `bad_request, api_error, unreachable, refused,
model_not_found, save_failed, empty, empty_completion`). Result = `(m || 'Analysis failed' + (c ? ' (' + c + ')' : '') +
'.') + extra` (the fallback says "Analysis failed" for comparisons too). Codes produced by the queue itself: `gone`,
`save_failed`, `notext`, `noorig`, `nofic`, `empty` (no events), `cancelled`. Keep the claude.ai-only entries or drop
them; Python never raises them.

`trunc(s, n)` (470): `s = str(s or '')`; if longer than `n`: `s[:n-1].rstrip() + '…'`. JS counts UTF-16 code units;
Python counts code points (differs only for astral characters such as emoji; acceptable, or count UTF-16 units to be
exact).

---------------------------------------------------------------------------------------------------------------------

## 10. Function-by-function behaviour

### 10.1 `enqueue(kind, sid, o = {})` (2355-2381) - both
`o`: `{eng?, model?, deep?, quiet?}`. Returns the job, or null if refused.

Page part (keep, in order):
1. no open project -> return null.
2. (await `Q.loaded` - drop.)
3. Example project open (`P.sample`): `materialize()` (it becomes a real project with a new `p…` id), `queueSave()`,
   `render()`. Python: the page must create/store the project (storage API) and get its id **before** enqueueing.
4. `p0 = P`; story missing -> return null (no toast). The job is for `p0` even if another project is opened meanwhile.
5. `eng = o.eng || defEng()`; `model = (eng in api/ollama) ? (o.model != null ? o.model : defModel(eng)) : ''`
   (`defModel` = remembered model or `''`); `deep = !!o.deep && eng !== 'quick'`.
6. `await flushSave()` - the page's pending edits must be stored before the job can read the project. Keep: the page
   must get its save acknowledged before it POSTs the job.
7. Toasts after the server answers (see 10.1 Python part).

Checks (Python, in this order; each refusal is a toast with `err=true` on the page and a null return):
| Condition | Browser text | Python |
|---|---|---|
| `eng === 'claude' && aiState !== 'ready'` | `Claude is not available here. Choose another engine.` | refuse unknown engines (`claude` included): code `bad_engine` |
| server engine and local server not running | ``Start the local server to use ${ENG[eng].short}: run npm start, then open http://localhost:8787.`` | not needed (the server is Python). Note: the browser did NOT check that the key/Ollama works; jobs fail later with `no_key`/`unreachable` etc. |
| `kind === 'analyse'` and `!s.text.trim()` | ``Add the text of “${trunc(s.title, 30)}” first.`` | code `notext` with this message |
| `kind === 'compare'` and no original or original has no `an` | `Analyse the original first.` | code `noorig` |
| `kind === 'compare'` and `!s.an` | `Analyse this fanfic first.` | code `nofic` |
| (new) story missing | (silent null) | code `gone` (404); page stays silent |
| (new) `kind === 'compare'` and `sid === originalId` | not checked (UI never offers it; would compare the original with itself) | recommend refusing (code `bad_request`) |

Then (Python): `addJob({kind, pid: p.id, pname: p.name, sid, stitle: s.title, role: s.role, oid: p.originalId, eng,
model, deep})`. If dup -> respond `{job, dup: true}`; page toasts `That is already in the queue.` unless `quiet`.
Else `touch(job, true)` (persist + `jobs` event) and `pump()`; respond `{job, dup: false, ahead}` with
`ahead = count(live jobs k != job with k.ord < job.ord)` (all projects, all engines, running ones included).
Page toast unless `quiet` or `eng === 'quick'` (quick jobs get no "queued" toast; they finish almost at once and the done
toast follows):
``${kind === 'analyse' ? 'Analysis' : 'Comparison'} of “${trunc(s.title, 32)}” queued with ${engDesc(eng, model)}${ahead ? `, after ${ahead} other job${ahead === 1 ? '' : 's'}` : ''}.``

### 10.2 Bulk enqueue (`queueall` / `realignall`, 3225-3230) - both
* `realignall`: every fanfic (ficIds order) with an `an` -> `enqueue('compare', id, {quiet: true})` (default engine).
  Button enabled only if some fanfic has `an` and the original has `an`.
* `queueall`: `[original, ...fanfics]` with no `an`, non-blank text, and no pending job (on the example: no pending
  check) -> `enqueue('analyse', id, {quiet: true})`.
* Stops if the open project changed (`P === p0`). `n` = number of truthy returns (a duplicate returns the existing job,
  so it counts). If `n`: toast ``${n} ${realignall ? (n === 1 ? 'comparison' : 'comparisons') : (n === 1 ? 'analysis' : 'analyses')} queued with ${engDesc(defEng(), defModel(defEng()))}.``
* Python: `POST /api/projects/{pid}/jobs/bulk {kind, eng?, model?}` -> `{n, jobs}`; same selection rules and order
  (original first, then `ficIds` order); each item goes through the same checks/dedup as 10.1; refusals are skipped
  silently (quiet).

### 10.3 `pump()` (2384-2397) - python
Only when this process runs the queue and start-up recovery is done (`Q.leader && Q.ready`; Python: `ready`).
```
cancel the wake timer; wake = +inf; now = time_ms()
active = number of jobs in `running` (the set of started jobs) whose eng != 'quick'
for j in jobs (sorted):
    if j.status == 'waiting' and j.retryAt > now: wake = min(wake, j.retryAt); continue
    if j.status not in ('queued', 'waiting'): continue
    if paused or blockedBy(j): continue
    (if j.eng == 'claude' and aiState == 'checking': continue)        # drop
    if j.eng != 'quick':
        if active >= conc: continue
        active += 1
    start j  (runJob: status becomes 'running' BEFORE the loop continues)
if wake < inf: schedule pump() after max(300, wake - time_ms() + 50) ms
```
Rules to keep:
* `runJob` sets `status = 'running'` synchronously before its first await, so a later job on the same text in the same
  loop sees it as running and is blocked. Python (asyncio): mutate the job to running in `pump` (or synchronously at the
  top of a non-async `start_job`) and only then `create_task` the async body.
* `paused` stops new starts only; running jobs continue; `waiting` jobs whose time has come do not start while paused.
  The wake timer is still armed while paused.
* `quick` jobs ignore `conc` (they always start if not paused/blocked) and do not count toward `active`.
* `conc` is one limit over all LLM engines together. Per-provider limits exist one layer down: every LLM request takes a
  slot of a FIFO semaphore per provider (`ANTHROPIC_CONCURRENCY` default 4, `OLLAMA_CONCURRENCY` default 1, read from
  settings each time; server.mjs 342-388). While waiting the job shows `sub` = ``Waiting for ${who}: ${ahead} request${ahead === 1 ? '' : 's'} ahead``
  (or ``Waiting for ${who}…`` when ahead is 0/absent), `who` = `Ollama` | `the Claude API` (index.html 1290). Python
  must keep both layers (llm.md §8).
* Callers: after enqueue, after every runJob end, after every command, after start-up, on wake timer. (Browser also: on
  every `jobs` broadcast and when Claude availability resolved - drop.)

### 10.4 `jobCtx(j, signal)` (2398-2410) - python
See llm.md §2 for the full table. Summary: `step(t)` sets `step=t, sub='', chars=0`; `sub(t)`; `prog(i, n)` sets
`prog={i,n}`; `chars(c)` sets `chars=c` and clears a `sub` starting with `Waiting`; `started(m)` sets `modelUsed=m` (if
non-empty string) and clears a `Waiting…` sub; each of these does `touch(j, false)`. `usage(u)` adds
`Number(u.input)||0`, `Number(u.output)||0` into `j.usage` (created as `{input:0, output:0}`), no touch. `save()`:
`j.cp = ctx.cp`, persist the job **now**, notify (`jobsChanged(false)`). `ctx.cp` starts as `j.cp` and may be replaced
by the engine; it is copied back only by `save()`.

### 10.5 `runJob(j)` (2411-2436) - python
Start (synchronous part):
```
running[j.id] = cancel handle
status='running'; started = started or nowIso(); attempts += 1; error=None; errCode=None; retryAt=0
step = 'Resuming…' if (cp or phase) else 'Starting…'; sub=''; chars=0      # prog, note, usage, modelUsed NOT reset
touch(j, big=True)
```
Body: (browser: `probeServer(false)` first if the server config was not loaded yet - drop; Python has the settings.)
`kind == 'analyse'` -> `jobAnalyse(j, ctx)`, else `jobCompare(j, ctx)`.
Success: `status='done'; cp=None; step=''; sub=''; prog=None`; page toast
``${kind === 'analyse' ? 'Analysed' : 'Compared'} “${trunc(j.stitle, 36)}”${j.note ? `; ${j.note}` : ''}.``
Failure: §9.1. Failed toast (err): ``Could not ${kind === 'analyse' ? 'analyse' : 'compare'} “${trunc(j.stitle, 30)}”: ${j.error}``.
End (always): if not live -> `finished = nowIso()`; remove from `running`; `touch(j, true)`; `pump()`.
In the browser the toasts showed only in the tab running the queue (see open question 2).

Cancellation: `jobCmd('cancel')` aborts the controller; only the LLM request path observes it (llmJSON checks before
each request; the HTTP stream is aborted). A project write in progress is never interrupted, and work that does not
check (quick engine, the post-analysis bookkeeping) runs to its end - e.g. an original's analysis cancelled after its
result was stored finishes as `done`. Python: use a per-job cancel `Event` checked by the LLM layer (and close the
provider HTTP stream), **not** `Task.cancel()` across `ProjectStore.update` (a cancelled await around a thread write
would leave the project written but the job `cancelled`).

### 10.6 `jobAnalyse(j, ctx)` (2489-2535) - python
If `j.phase !== 'align'` (step 1, analysis):
1. `readAt = nowIso()`.
2. Read the project (`getProject` -> `ProjectStore.get`); story missing (or project missing) -> `{code:'gone'}`.
3. `src = {title, text}`; `!text.trim()` -> `{code:'notext'}`. `j.stitle = s0.title`.
4. quick: `ctx.step('Scanning sentences for events and names…')`, `an = quickExtract(text)` (Python: run CPU work in a
   worker thread so the server stays responsive); else `an = await llmExtract(src, ctx)`.
5. `!an.events.length` -> `{code:'empty'}`.
6. Write (§8.1) -> `info`. Then `phase='align'`, `cp=None`, `ctx.cp=None`, `pname = info.pname or pname`, persist now.
7. If `info.role === 'original'` (a) - queue comparisons of every analysed fanfic straight after this job:
   ```
   added = []
   for f in info.fics:                                   # ficIds order, analysed ones only
       if any(k is not j and live(k) and k.pid == j.pid and k.sid == f.id for k in jobs): continue
       r = addJob({kind:'compare', pid:j.pid, pname:j.pname, sid:f.id, stitle:f.title, role:'fanfic', oid:j.sid,
                   eng:j.eng, model:j.model, deep:False, ord:j.ord})
       if not r.dup: added.append(r.job)
   if added:
       live = [k for k in jobs if live(k) and k not in added]     # sorted order; j is in it (running)
       insert `added` right after j in `live`; setOrder(live); touch(each added, big)
       j.note = f"comparing {n} fanfic{'' if n == 1 else 's'} with it next"
   return                                                 # -> done
   ```
   Note `oid: j.sid` (the original being analysed), same engine/model as this analysis, never deep.
8. Else if `!info.origReady`: `j.note = 'analyse the original to compare it'`; return (done).

Step 2 (comparison; also the resume point when `phase === 'align'`):
9. If `j.role === 'original' || j.sid === j.oid`: return (done). (Uses the role at enqueue time.)
10. `oj` = the **last** (sorted order) live job other than `j` with the same `pid` and `sid === j.oid`. If any (b):
    ```
    r = addJob({kind:'compare', pid, pname, sid:j.sid, stitle:j.stitle, role:'fanfic', oid:j.oid, eng:j.eng,
                model:j.model, deep:False, ord:oj.ord})
    if not r.dup:
        live = [k for k in jobs if live(k) and k is not r.job]; insert r.job right after oj; setOrder(live); touch(r.job, big)
    j.note = 'it will be compared when the original is done'
    return                                                  # -> done; the comparison waits (blockedBy) for oj
    ```
11. Else `await alignJob(j, ctx)` (the comparison runs inside this analysis job; the result note of 8.2 may be set).

Between step 1 and step 2 there must be no interleaving with other queue mutations that could invalidate the
`jobs` scan (asyncio: no `await` between the scans and `addJob`/`setOrder`).

### 10.7 `alignJob(j, ctx)` (2537-2551) - python (`jobCompare` = this)
1. Read project; `o = stories[originalId]` (run-time original), `f = stories[j.sid]`.
   `!f` -> `gone`; `!f.an` -> `nofic`; `!o || !o.an` -> `noorig`.
2. `oSig = o.analyzedAt`, `fSig = f.analyzedAt`; deep copies `O = {title: o.title, an}`, `F = {title: f.title, an}`;
   `j.stitle = f.title`.
3. quick: `ctx.step('Matching beats by shared words and ideas…')`, `al = quickAlign(O.an, F.an)`; else
   `al = await llmAlign(O, F, ctx)`.
4. Write §8.2.

### 10.8 `jobCmd(op, id, arg)` (2553-2576) - both
Page sends; Python executes. Every command ends with `pump()` (leader path). Unknown ids / non-applicable commands are
silently ignored (no error, no toast).

| op | Applies when | Effect |
|---|---|---|
| `pause` (arg bool) | always | `paused = !!arg`; persist; `jobs` event. Running jobs continue. |
| `conc` (arg) | always | `conc = clamp(Number(arg) || 1, 1, 3)`; persist; `jobs` event; pump may start more. |
| `cancel` | job live | running -> abort (runJob turns it `cancelled`); queued/waiting -> `status='cancelled'`, `finished=now`, touch(big). `cp`, `phase`, `error` kept. |
| `retry` | job not live (done, failed, cancelled) | `status='queued', attempts=0, error=None, errCode=None, finished=None, started=None, retryAt=0, note=''`; touch(big). `cp`, `phase`, `ord`, `usage`, `modelUsed`, `prog` kept -> resumes from the checkpoint; an analysis with `phase='align'` only redoes the comparison. The UI offers Retry only for failed/cancelled; the command also accepts `done` (where `phase='align'` would skip the analysis) - recommend refusing `done` (open question 4). |
| `now` | job `waiting` | `retryAt = 0`; touch(big); pump starts it if not paused/blocked/full. |
| `remove` | job not `running` | delete it (from list and disk); `jobs` event. Accepts queued/waiting too (UI shows Remove only for finished). |
| `up` / `down` | job queued or waiting | see below |
| `clear` | always | delete every non-live job; `jobs` event. |
| `cancelwhere` (arg `{pid, sid?}`) | always | `cancel` every live job with `pid` and (no `sid` or `x.sid === sid`). Called on project delete (3065) and fanfic remove (3234, not on the example). Matches `sid` only, not `oid`. Python: do this inside the delete endpoints themselves, and keep the command. |
| `open` | page only | `openJobs(false); openProject(j.pid)` (button shown on done jobs of another project) |

`up`/`down` exactly:
```
lv = [x for x in jobs if x.status in ('queued', 'waiting')]       # sorted order; running jobs not movable
i = lv.index(j) (or -1); k = lv[i-1] (up) / lv[i+1] (down)
if i >= 0 and k exists:
    all = [x for x in jobs if live(x)]        # taken in the order BEFORE the swap (list not re-sorted yet)
    j.ord, k.ord = k.ord, j.ord
    exchange the positions of j and k in `all`
    setOrder(all); touch(j, big); touch(k, big)
```
(In JS the swap happens first but `Q.jobs` is not re-sorted until `setOrder`, so `all` reflects the pre-swap order.
In Python build `all` before re-sorting.) Running jobs between them stay where they are; `setOrder` renumbers as needed.

### 10.9 `initQueue()` (2585-2613) - python (start-up)
Browser: open IDB (5 s timeout), read jobs, resolve `Q.loaded`; request the `cbm-queue` Web Lock (held until the tab
closes); the holder runs `lead()`; without Web Locks (page not on a secure origin) or without IDB, each tab ran its own
in-memory queue. `lead()`:
1. re-read stored jobs, keep this tab's not-yet-stored jobs, store them;
2. reload `paused`/`conc` (another tab may have changed them);
3. every job with `status === 'running'` (its tab closed mid-job): `status='queued'`, `step=''`,
   `attempts = max(0, attempts - 1)` (the interrupted start does not count); persist;
4. replay recent commands (`lateCmds`, drop);
5. `ready = true`, notify, render, `pump()`.

Python start-up: load `queue.json` (`paused`, `conc` clamped 1..3, default `False`/1) and every job file (skip unreadable
files with a log line), sort, apply step 3, persist recovered jobs, `ready = True`, `pump()` (waiting jobs re-arm the
wake timer from their stored `retryAt`). On a clean shutdown, running jobs may simply be left `running` on disk; step 3
handles them at the next start (or abort them and write `queued` with `attempts - 1` directly).

### 10.10 `lastFailed(pid, sid, since)` (2318-2323) - python
```
r = None
for j in jobs (sorted):
    if j.pid == pid and j.sid == sid and j.status == 'failed' and (not since or str(j.finished) > since)
       and not any(k.pid == pid and k.sid == sid and k.status == 'done' and str(k.finished) > str(j.finished)
                   and (k.kind == j.kind or (k.kind == 'compare' and j.phase == 'align')) for k in jobs):
        r = j
return r          # the LAST qualifying job in ord order (not necessarily the latest finished)
```
`since` = the story's `analyzedAt` (failures from before the current analysis's read time are hidden). A failure is
resolved by a later successful job of the same kind, or - for an analysis that failed in its comparison step - by a later
successful comparison. String comparison of ISO timestamps (§2).

---------------------------------------------------------------------------------------------------------------------

## 11. Persistence (replaces IndexedDB `jobs`) and when it happens

Browser: object store `jobs` (keyPath `id`) in DB `canon-beat-mapper` v2; one record per job; writes are fire-and-forget
(errors swallowed); only the leader writes (followers wrote only the jobs they enqueued).

Python suggested layout (data dir from storage.md): `jobs/<id>.json` (one file per job: checkpoints can be large and are
written often) + `queue.json` `{paused, conc}`. Atomic write (temp + fsync + `os.replace`). Write errors: log, never fail
the job (parity), but keep the in-memory state.

Write points (keep):
| When | Timing |
|---|---|
| status change, order change, enqueue, command (`touch(j, true)`) | immediately |
| progress (`step/sub/prog/chars/started`, `touch(j, false)`) | at most once per 1.2 s per job (a later big touch cancels the timer and writes at once) |
| `ctx.save()` (checkpoint) | immediately, before the engine continues |
| analysis stored (`phase='align'`, `cp=None`) | immediately (2510) |
| start-up recovery | immediately |
| remove / clear | delete files |
| pause / conc | write `queue.json` |

The browser kept `paused`/`conc` in localStorage (shared by all tabs of one browser). Python: one value for the
program, shared by every page.

---------------------------------------------------------------------------------------------------------------------

## 12. Cross-tab behaviour the browser provided, and the Python equivalent

| Browser mechanism | Behaviour | Python |
|---|---|---|
| Web Lock `cbm-queue`, `Q.leader` | exactly one tab runs jobs; when it closes another tab takes over and resumes running jobs from checkpoints | the server process is the only runner; restart recovery §10.9 |
| IDB `jobs` store | jobs survive reloads/closing all tabs (they paused while no tab was open) | job files; jobs keep running with no page open |
| follower `enqueue` -> `saveJob` + `Q.unsaved` | a tab that does not run the queue can still add jobs (dedup against its copy) | `POST` to the server |
| BroadcastChannel `cmd` + `lateCmds` | commands from any tab reach the runner, even during a hand-over | HTTP commands to the server |
| BroadcastChannel `jobs {big}` + `reloadJobs` | every tab shows the live queue; `big` = status/order changed (re-render tiles/tabs) vs progress only | `jobs` events over the event stream (§14.2) |
| BroadcastChannel `project {pid}` (sent by `savedList` after a job write) | tabs merge the job's result into the open project without losing their own edits | `project` events (storage.md §9), page merges (storage.md §4.6) |
| `withProject` under `lockProject` + `syncLive` first | a job result never overwrites concurrent edits of other fields | `ProjectStore.update` under the project lock on the current record, touching only §8 fields; page saves are field-level/CAS (storage.md) |
| `beforeunload` when no IDB | warn that closing loses an in-memory queue | none needed |
| `aiState` gating of `claude` jobs | wait until claude.ai availability is known | engine dropped |

---------------------------------------------------------------------------------------------------------------------

## 13. Queue display (page) - exact behaviour

### 13.1 Static texts
* `JST` (2633): `{queued: 'Queued', running: 'Running', waiting: 'Retrying soon', done: 'Done', failed: 'Failed',
  cancelled: 'Stopped'}`.
* `jobTitle(j, ing)` (2634): ``${kind === 'analyse' ? (ing ? 'Analysing' : 'Analyse') : (ing ? 'Comparing' : 'Compare')} “${trunc(j.stitle, 44)}”``.
* `dur(ms)` (2635): `s = max(0, round(ms/1000))`; `< 60` -> ``${s} s``; `< 3600` -> ``${floor(s/60)} min ${s % 60} s``;
  else ``${floor(s/3600)} h ${floor(s % 3600 / 60)} min``.
* `elapsed(j)` (2636): `started ? dur((finished ? parse(finished) : now) - parse(started)) : ''`.
* `fmtWhen(iso)` (469): locale date, `{dateStyle: 'medium', timeStyle: 'short'}`, `''` for empty/invalid.
* `engDesc(e, m)` (1221): `ENG[e].short` + (server engine ? `' · ' + (m || serverDefaultModel(e) || 'default model')` : '').

### 13.2 `jobDyn(j)` (2637-2644) - the live line of a row (`[data-jdyn]`)
* running: `[step, sub, chars ? `${chars.toLocaleString()} characters received` : '', elapsed(j)].filter(Boolean).join(' · ')`
* waiting: ``${error || 'Busy.'} Trying again ${retryAt > now ? 'in ' + dur(retryAt - now) : 'now'} (attempt ${attempts + 1} of 4).``
* queued, first match of: paused -> `Queue paused.`; `b = blockedBy(j)` -> ``Waits for “${trunc(b.stitle, 30)}” to finish.``;
  (claude & not ready -> `Waiting for Claude.` - drop); `phase === 'align' || cp` -> `Will resume where it stopped.`;
  else `Waiting for a free slot.`
* done: ``Done in ${elapsed(j)}${note ? `; ${note}` : ''}.`` + (usage with input or output ? `` ${(input + output).toLocaleString()} tokens.`` : '')
* cancelled: ``Stopped ${fmtWhen(finished)}.`` + (`cp || phase` ? ` Retry resumes where it stopped.` : '')
* failed: `fmtWhen(finished)` (the error is shown in its own line by jobRow)

### 13.3 `storyJobText(sid)` (2645-2651) - job line under a story (`[data-jl]`)
Empty on the example project. With `j = pendingJob(P.id, sid)`:
* running: ``${jobTitle(j, true)}: ${j.step || 'starting…'}``
* waiting: ``Waiting to retry: ${j.error || ''}``
* queued: ``Queued: ${kind === 'analyse' ? 'analysis' : 'comparison'} with ${engDesc(j.eng, j.model)}.``
Else `f = lastFailed(P.id, sid, story.analyzedAt)`: ``Last ${f.kind === 'analyse' ? 'analysis' : 'comparison'} failed: ${f.error}``
(gets CSS class `bad` when it matches `/^Last .* failed/`), else `''` (element hidden).

### 13.4 `jobRow(j, lv)` (2653-2666), `lv` = queued+waiting jobs in order
`<li class="jrow {status}">`: title `jobTitle(j)` (also as `title` attribute) + status label `JST[status]`; meta line
``${trunc(pname, 40)} · ${engDesc(eng, modelUsed || model)}${deep ? ' · deep read' : ''}``; progress bar only when
running: `pc = prog && prog.n ? prog.i / prog.n : null`, class `ind` (indeterminate animation) when `pc` is null or 0,
width `pc ? max(4, pc*100) : 30` %; empty `[data-jdyn]` line (filled by `updJobDyn`); failed with error -> `<div
class="warn">error</div>`. Buttons, in order:
* live: `Stop` (running) / `Cancel` -> `cancel`
* waiting: `Retry now` -> `now`
* failed or cancelled: `Retry` -> `retry`
* `↑` (aria "Move up") if index in `lv` > 0; `↓` ("Move down") if in `lv` and not last
* done and its project is not the open one: `Open project` -> `open`
* not live: `Remove` -> `remove`

### 13.5 `renderJobsUi()` (2680-2702)
* badge `#jobsBadge`: hidden when no live jobs; text = live count; class `idle` when none running.
* `#bJobs` aria-label: ``Jobs: ${running} running, ${live - running} waiting`` or `Jobs`.
* pill `#job` shown when there are live jobs and the panel is closed (`body.has-pill` toggled). Label `#jobL`:
  running -> `jobTitle(running[0], true)` + (more than one running ? `` and ${running - 1} more`` : ''); else paused ->
  `Queue paused`; else ``${live} job${live === 1 ? '' : 's'} waiting``. `#jobStop` visible when something runs, targets
  `running[0]` (cancel). `#jobPb` (indeterminate bar) visible when running.
* panel open: list = all jobs in order via `jobRow` (re-set only if the HTML changed, keeping focus), or the empty text
  `Nothing queued. Analyses you start join this queue, run one after another, and keep going in the background while you work.`;
  `#jpPause` text `Resume queue`/`Pause queue` + `aria-pressed`; `#jpConc` value = conc; `#jpClear` disabled when no
  finished jobs; `#jpNote` = browser text `The queue is kept in this browser: close or reload the page and it resumes from
  the last finished step.` / `This queue lasts only while the page is open.` + ` Another tab is running it.` -> needs
  new wording (open question 5), e.g. "The queue runs in the Canon Beat Mapper program: it keeps going when you close or
  reload this page, and resumes from the last finished step if the program restarts."
* then `updJobDyn()`.

### 13.6 `updJobDyn()` (2703-2711) and the tick
Fill every `[data-jdyn]` with `jobDyn`, every `[data-jl]` with `storyJobText` (hidden when empty, `bad` class), and the
pill subline `#jobS` = `[cur ? [cur.step, cur.sub].filter(Boolean).join(' · ') : (live[0] ? jobDyn(live[0]) : ''), more ? `${more} more queued` : ''].filter(Boolean).join(' · ')`
with `cur = running[0]`, `more = live - running`. A 1 s interval calls it while any job is running or waiting (elapsed
time and retry countdown).

### 13.7 `scheduleJobsUi(big)` (2675-2679)
Coalesce: one `renderJobsUi()` at the next animation frame or after 250 ms (rAF is paused in background tabs). If any
coalesced call had `big` and a project is open: also `renderHero()` (tiles show "Analysing…/Comparing…/Waiting to
retry/Queued"), re-render the tab if it is `sources` or `scores` (keeping focus), and redraw the map if the original has
no analysis yet (its empty state shows the original's job line). Progress-only updates do not re-render those.

### 13.8 `openJobs(on)` (2713-2717)
No-op if already in that state; toggles `#jobsPanel`, `aria-expanded` on `#bJobs`, forces panel HTML refresh, focuses
`#jpClose` when opening and `#bJobs` when closing. Escape inside the panel closes it; zoom keys are ignored while focus is
in the panel (3339).

### 13.9 Other display places that read the queue
* Tiles (1851-1852): per fanfic `pj = pendingJob`; text `Analysing…`/`Comparing…` (running), `Waiting to retry`,
  `Queued`.
* Empty map (2049-2050): when the original has a pending job show its job line + `Show the queue` button instead of the
  Analyse buttons.
* Scores tab rows (2175): Analyse/Compare-again buttons only when no pending job.
* Sources cards (2260-2263): pending -> `Show in queue` button instead of Analyse/Options/Quick/Compare-again; the
  "original changed"/"text edited" warnings hidden while pending; job line `data-jl`; "Analyse all not yet analysed
  (n)" counts texts with no pending job (2269).

---------------------------------------------------------------------------------------------------------------------

## 14. Python API proposal for this area

### 14.1 JobView (what pages receive)
The job record (§2) **without `cp`**, plus:
* `resumable`: `bool(cp) or phase != ''` (replaces the page's `j.cp || j.phase` tests);
* `blockedBy`: id of `blockedBy(j)` for queued/waiting jobs, else null (the page looks up its `stitle` in the same list);
Queue snapshot: `{paused, conc, now: server epoch ms, jobs: [JobView sorted by (ord, id)], storyStatus}` where
`storyStatus` maps `"<pid>/<sid>"` (every text that has a job in the list) to `{pending: jobId|null, lastFailed:
jobId|null}` (`lastFailed` computed with that story's current `analyzedAt`). `now` lets the page correct clock skew for
`retryAt` countdowns.

### 14.2 Events (same stream as storage.md's `project` events)
* `jobs {big, ...snapshot}` - after any status/order/command/enqueue change (`big: true`, coalesce ~100 ms) and for
  progress (`big: false`, at most ~4 per second overall). The page replaces its job list and calls
  `scheduleJobsUi(big)`.
* `jobEnded {job: JobView, outcome: 'done'|'failed'}` - for the done/failed toasts (§10.5). (Cancelled jobs get no toast.)
* `project {pid, rev, ...}` - written by the store after each job write (storage.md).

### 14.3 Requests
| Method | Path | Body | Answer |
|---|---|---|---|
| GET | `/api/jobs` | | snapshot (§14.1) |
| POST | `/api/projects/{pid}/jobs` | `{kind, sid, eng?, model?, deep?}` | `{job, dup, ahead}`; refusals 4xx `{error: {code, message}}` with codes/messages of §10.1 |
| POST | `/api/projects/{pid}/jobs/bulk` | `{kind: 'analyse'\|'compare', eng?, model?}` | `{n, jobs}` (§10.2) |
| POST | `/api/jobs/{id}/{op}` | op in `cancel, retry, now, remove, up, down` | `{ok: true, applied: bool}` (not-applicable -> `applied: false`, no error) |
| POST | `/api/queue` | `{paused?: bool, conc?: 1..3}` | snapshot |
| POST | `/api/queue/clear` | | snapshot |
| POST | `/api/queue/cancel` | `{pid, sid?}` | `{cancelled: n}` (cancelwhere) |

`eng`/`model` omitted -> the server's default engine/model (engines area; today `defEng()`/`defModel()` read
`cbm:engine`/`cbm:model:<eng>` from localStorage, see open question 3).

---------------------------------------------------------------------------------------------------------------------

## 15. Page needs

1. The full job list (all projects, sorted, without checkpoints) with `paused`, `conc`, per-job `blockedBy` and
   `resumable`, and the server time - for the badge, pill, panel rows and live lines.
2. Live updates of that list: status/order changes (big) and progress (`step`, `sub`, `prog`, `chars`, `modelUsed`,
   `usage`) a few times per second.
3. Per-text queue status for the open project (`pending` job, `lastFailed` job) - for tiles, sources cards, scores rows,
   empty map, and the "Analyse all not yet analysed (n)" count.
4. An enqueue call returning `{job, dup, ahead}` or a refusal `{code, message}` - for the queued / already-queued /
   refusal toasts; and a bulk enqueue returning `n`.
5. Command calls: cancel/stop, retry, retry now, remove, move up/down, clear finished, pause/resume, run-at-once (1-3),
   cancel all jobs of a project / of a text.
6. A notification when a job finishes (done with `note`, or failed with `error`) - for the toasts.
7. A `project` notification whenever a job writes a result (analysis, comparison, stale marks), so the open page
   re-reads/merges the project, re-renders the map/tabs and clears a selection on a re-analysed story.
8. The default engine and model to show in "Analyse with …" buttons and to send with enqueue (engines area).
9. Engine labels (`ENG[e].short`) and the server default model per provider for `engDesc` (engines area).
10. The order guarantee: a save of the page's pending edits is acknowledged before the enqueue request is sent.

---------------------------------------------------------------------------------------------------------------------

## 16. Invariants (must hold in the port)

1. At most one live job per text is `running` at a time; jobs on one text run in queue order.
2. A comparison never runs while a job on its original that is ahead of it (or running) is live.
3. Live jobs' `ord`s are strictly increasing in list order after every `setOrder`; `ord`s are integers.
4. `status === 'running'` iff the job is in `running` (except transiently inside start/end); on start-up no job is
   `running`.
5. A job in `waiting` has `finished = null` and `error`/`errCode` set; `retryAt` is the wake time set when it entered
   `waiting` (or 0 after a `now` command, meaning "as soon as it is not paused/blocked and a slot is free").
6. `attempts` counts real starts; an interrupted start (process stopped) is not counted; at most 4 starts per manual
   (re)queue for transient errors.
7. `cp` is persisted before the engine proceeds past each checkpoint; a stopped/failed/cancelled/restarted job resumes
   from it; `cp` is cleared once the analysis is stored and on done.
8. After an analysis is stored, `phase === 'align'` is persisted before any comparison work, and the analysis is never
   redone by that job.
9. `story.analyzedAt` = time the text was read for that analysis; comparisons are marked stale if either analysis
   changed during the comparison.
10. Re-analysing the original marks every existing comparison stale; re-analysing a fanfic removes its comparison.
11. Job writes touch only the fields of §8 and are atomic; they never revert a concurrent edit to another field.
12. `cancel` never leaves a project half-written.
13. `paused` prevents starts only.
14. The JobView never contains `cp`.

---------------------------------------------------------------------------------------------------------------------

## 17. Port risks (easy to lose or get wrong)

1. Starting a job asynchronously before marking it `running` lets two jobs on one text start in the same pump pass.
2. `blockedBy` must consider running jobs even when they are behind in order, and `oid` for comparisons only.
3. Dedup is against `queued` only and compares `model` after `|| ''` and `deep` after `!!`.
4. Retry delay index uses `attempts - 1` after the increment; `api_error` 4xx (not 408/409) is final; missing `status`
   is retryable; the waiting text says "attempt {attempts+1} of 4".
5. Start-up recovery decrements `attempts` and blanks `step`; it does not touch `cp`/`phase`/`started`.
6. Manual retry keeps `cp`, `phase`, `ord`, `usage`, `modelUsed`; resets `started`, `note`, `attempts`. A transient
   wait keeps `started` (elapsed includes the wait). `note`, `prog`, `usage` are not reset at the start of an attempt.
7. `up`/`down`: build the live list in the pre-swap order; running jobs cannot be moved.
8. `setOrder` uses `floor(prev) + 1` and touches only renumbered jobs; finished jobs keep their `ord`.
9. Auto-compares: for an original, after the job itself, only analysed fanfics with no live job, same eng/model, not
   deep; for a fanfic, after the original's **last** live job, with `ord` copied then fixed by `setOrder`.
10. `alignJob` uses the run-time `originalId`; `oid` is only for dependencies and the `sid === oid` short-cut.
11. `analyzedAt = readAt` (before reading), ISO with milliseconds and `Z`; string comparisons in `lastFailed` and the
    "edited" warning depend on this exact format.
12. `lastFailed` returns the last match in `ord` order and treats a later successful comparison as resolving an
    analysis that failed with `phase === 'align'`.
13. Cancellation via `Task.cancel()` can interrupt a store write; use a cancel flag checked by the LLM layer; an
    original's analysis cancelled after its write ends `done`.
14. `quick` jobs bypass `conc` and must not block the event loop (run in a worker thread), but queue mutations
    (addJob/setOrder/status) must stay on the event-loop thread.
15. Checkpoints can be megabytes: do not send `cp` to pages; do not rewrite every job file on every progress tick (1.2 s
    throttle per job; checkpoints immediately).
16. Error text: the `extra` rule of `errMsg` (message appended only for unmapped codes and the eight listed codes, 180
    chars); unexpected exceptions become `Analysis failed. <message>` with `errCode 'error'`.
17. Toast suppression: no "queued" toast for quick or `quiet`; bulk enqueue counts duplicates as queued.
18. The example project must become a real project before any job is queued on it; jobs never run on the example, and
    the example shows no job lines.
19. Deleting a project / removing a fanfic cancels its live jobs (by `pid` / `pid + sid`); a job that still reaches a
    missing project/story fails with `gone` ("The project or text was removed.").
20. The pump wake timer for `waiting` jobs must be re-armed after start-up from stored `retryAt` (wall-clock ms).
21. The panel lists finished jobs in `ord` position (not at the end) and the job list is global across projects.

---------------------------------------------------------------------------------------------------------------------

## 18. Tests the port should have (queue)

* Ordering/dependency: analyse fic A then compare A queued -> compare waits; move compare up -> analysis waits instead.
* Original re-analysis with 3 analysed fanfics (one with a live job) -> 2 compares inserted right after it, `note`
  "comparing 2 fanfics with it next", following jobs renumbered.
* Fanfic analysis while the original's analysis is queued -> compare inserted after the original's last live job,
  note "it will be compared when the original is done"; compare runs after it.
* Transient error sequence with a fake provider: waiting 30 s / 120 s / 300 s, then failed on the 4th; `api_error` 400
  fails at once; 408/409/500/no status retry.
* Cancel running (LLM stream aborted, `cancelled`, `cp` kept, Retry resumes: "Resuming…", fewer provider calls).
* Process restart with a running job -> queued, attempts - 1, resumes from checkpoint.
* Dedup: same queued job -> `dup: true`; same job while running -> new job.
* Concurrency: conc 1 with 2 LLM jobs on different texts -> one runs; quick job still runs; conc 2 -> both.
* Pause: running continues, queued does not start, waiting does not retry.
* Stale detection: original re-analysed during a comparison -> `al.stale`, note set.
* Concurrent page edit of a story title during a job -> title kept, `an` written.
* `lastFailed`: failed analysis hidden after a later done analysis; failed align-phase analysis hidden after a later done
  comparison; failures before `analyzedAt` hidden.

---------------------------------------------------------------------------------------------------------------------

## 19. Open questions

1. Undo of job results: the browser made a job result an undo step only in the tab running the queue with the project
   open (storage.md open question 2). Keep (server event carries enough to build an undo step) or drop?
2. Toasts for job done/failed: the browser showed them only in the tab running the queue. Show them in every open page,
   or only in pages that have the job's project open / that enqueued it?
3. Default engine/model (`cbm:engine`, `cbm:model:<eng>`) - per browser (localStorage, page sends `eng`/`model` with
   every enqueue) or a Python setting shared by all pages?
4. Restrict `retry` to failed/cancelled and `remove` to finished jobs on the server (the browser command accepted `retry`
   on `done` - which would skip the analysis for `phase='align'` - and `remove` on queued/waiting)?
5. Wording of the panel note (`#jpNote`) and of the refusal for the dropped `claude` engine.
6. Should enqueue refuse an engine that is known not to work (no API key, Ollama unreachable), or keep the browser's
   behaviour (queue it; it fails/waits with `no_key`/`unreachable`)?
7. On shutdown, should running jobs be aborted and stored as `queued` immediately, or left for start-up recovery?
8. Should `compare` with `sid === originalId` be refused (recommended), given the UI never offers it?
